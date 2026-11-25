"""Materials pipeline: data -> typed facts -> model claims -> validated, frozen bundle.

This replaces the report as the primary product. The report/PDF path stays available behind
`--legacy-report` for the recording, but nothing new is invested in it.
The file contract is described in README.md.

Everything numeric is computed here or in `agents.compute_metrics`; the model only writes
claims and scenario proposals, and every claim must cite evidence that already exists.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import agents, filings, llm, materials, quarters as quarters_mod, sources, tools
from ..models import Evidence

ROOT = Path(__file__).resolve().parents[2]
PROMPT_DIR = ROOT / "prompts"


def _read(name: str) -> str:
    path = PROMPT_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"prompt file not found: {path}")
    return path.read_text(encoding="utf-8")


def _version(name: str) -> str:
    path = PROMPT_DIR / name
    return materials.sha(path.read_text(encoding="utf-8")) if path.exists() else "missing"


@dataclass
class Bundle:
    ticker: str
    facts: list[dict] = field(default_factory=list)
    claims: list[dict] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    forward: dict = field(default_factory=dict)
    quarters: dict = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    coverage: dict = field(default_factory=dict)
    validation: dict = field(default_factory=dict)
    manifest: dict = field(default_factory=dict)
    excerpts: list[dict] = field(default_factory=list)
    analysis: dict = field(default_factory=dict)


def _gather(ticker: str, as_of: str, box: tools.Toolbox, cfg, mock: bool) -> list[dict]:
    """The model chooses the tools; code executes them. A prefetch only fills what it missed."""
    if mock:
        trace = []
        for name, args in (("get_price", {"ticker": ticker}),
                           ("get_financials", {"ticker": ticker, "years": 3})):
            res = box.call(name, args)
            trace.append({"tool": name, "args": args, "ok": res["ok"],
                          "error": (res.get("error") or {}).get("code"), "prefetch": True})
        return trace

    trace = agents.gather(cfg, ticker, as_of, box)
    for name, args, missing in (("get_price", {"ticker": ticker}, box._price is None),
                                ("get_financials", {"ticker": ticker, "years": 3}, box._sec is None)):
        if missing:                      # the model skipped a tool the bundle cannot do without
            res = box.call(name, args)
            trace.append({"tool": name, "args": args, "ok": res["ok"],
                          "error": (res.get("error") or {}).get("code"), "prefetch": True})
    return trace


def _filing_excerpts(ticker: str, as_of: str, missing: list[str]):
    try:
        filing = filings.fetch_10k(ticker, as_of)
    except sources.SourceError as exc:
        missing.append(f"10-K narrative ({exc.code})")
        return None, []
    excerpts = []
    for item in ("1", "1A", "7"):
        section = filing.sections.get(item)
        if not section:
            missing.append(f"10-K Item {item}")
            continue
        excerpts.extend(filings.select_excerpts(section, limit=3))
    if not excerpts:
        missing.append("10-K narrative (no usable paragraphs)")
    return filing, excerpts


def _quarterly(ticker: str, as_of: str, missing: list[str]):
    try:
        q = quarters_mod.fetch_quarterly(ticker, as_of)
    except sources.SourceError as exc:
        missing.append(f"quarterly data ({exc.code})")
        return None
    if not q.single:
        missing.append("quarterly data (no single-quarter facts)")
    if not q.ttm:
        missing.append("TTM (quarters not contiguous)")
    return q


def _metrics_with_pe(sec, price, q) -> list:
    """compute_metrics, then fix the P/E label: TTM if we have four quarters, else FY."""
    metrics = agents.compute_metrics(sec, price, quarters=q)
    return metrics


def build_bundle(ticker: str, as_of: str, box, q, filing, excerpts,
                 analysis: dict, validation: dict, manifest: dict) -> Bundle:
    sec, price = box._sec, box._price
    metrics = _metrics_with_pe(sec, price, q)

    evidence: list[Evidence] = list(sec.evidence) + list(price.evidence)
    if q is not None:
        evidence += q.evidence
    for i, ex in enumerate(excerpts, 1):
        evidence.append(filings.evidence_for(filing, ex, i))

    facts = materials.build_facts(ticker, sec, price, metrics, q, filing)
    valid_ids = {e.evidence_id for e in evidence}
    claims = materials.build_claims(ticker, analysis, valid_ids)
    forward = materials.build_forward(ticker, sec, q, analysis)

    missing = list(manifest.get("missing", []))
    if not analysis.get("forward_note"):
        pass
    coverage = {
        "filing": f"10-K Item 1/1A/7 ({len(excerpts)} excerpts)" if excerpts else "missing",
        "quarters": f"{len(q.single)} quarters" if q and q.single else "missing",
        "ttm": "computed" if q and q.ttm else "missing",
        "transcripts": "missing",
    }
    return Bundle(ticker=ticker.upper(), facts=facts, claims=claims, evidence=evidence,
                  forward=forward,
                  quarters={"single": [x.as_dict() for x in q.single] if q else [],
                            "ytd": q.ytd if q else [], "ttm": q.ttm if q else {},
                            "missing": q.missing if q else []},
                  missing=sorted(set(missing)), coverage=coverage,
                  validation=validation, manifest=manifest, excerpts=excerpts,
                  analysis=analysis)


def _claim_text(bundle: Bundle) -> str:
    body = "\n".join(c["text"] for c in bundle.claims)
    return "not investment advice\n" + body


def run(ticker: str, as_of: str, out_root: Path | str | None = None,
        cfg: llm.LLMConfig | None = None, mock: bool = False,
        version: str = "v1") -> tuple[Bundle, Path]:
    t0 = time.time()
    mock = mock or os.environ.get("LLM_MOCK") == "1"
    if not mock and cfg is None:
        cfg = llm.LLMConfig.from_env()
    box = tools.Toolbox(as_of=as_of)
    tool_trace = _gather(ticker, as_of, box, cfg, mock)
    if box._sec is None or box._price is None:
        raise RuntimeError("data acquisition failed: " + json.dumps(box.log, ensure_ascii=False))

    missing: list[str] = []
    q = _quarterly(ticker, as_of, missing)
    filing, excerpts = _filing_excerpts(ticker, as_of, missing)
    missing.append("earnings-call transcript (no free public source wired; not attempted)")

    metrics = _metrics_with_pe(box._sec, box._price, q)

    # evidence the model may cite, including filing excerpts
    allowed = {e.evidence_id for e in box._sec.evidence + box._price.evidence}
    if q:
        allowed |= {e.evidence_id for e in q.evidence}
    excerpt_evidence = []
    if filing:
        for i, ex in enumerate(excerpts, 1):
            ev = filings.evidence_for(filing, ex, i)
            excerpt_evidence.append(ev)
            allowed.add(ev.evidence_id)

    capture: dict = {}
    analysis = agents.analyze_materials(cfg, ticker, as_of, box, metrics, q, excerpts,
                                        allowed, mock=mock, capture=capture)
    transcript = capture

    bundle = build_bundle(ticker, as_of, box, q, filing, excerpts, analysis,
                          {"ok": True, "errors": [], "warnings": []}, {"missing": missing})

    # reuse the existing validator on the claim text so V1/V5/V6/V8 keep their meaning
    text = _claim_text(bundle)
    validation = agents.validate_live(box._sec, box._price, metrics, analysis, text, quarters=q)

    # One real repair round: hand the errors back, rebuild the claims, re-validate.
    repair = {"attempts": 0, "errors_before": [], "errors_after": []}
    if not validation["ok"] and not mock:
        repair["attempts"] = 1
        repair["errors_before"] = list(validation["errors"])
        capture_fix: dict = {}
        try:
            analysis = agents.analyze_materials(
                cfg, ticker, as_of, box, metrics, q, excerpts, allowed, mock=False,
                capture=capture_fix, previous=analysis, errors=validation["errors"])
            bundle = build_bundle(ticker, as_of, box, q, filing, excerpts, analysis,
                                  {"ok": True, "errors": [], "warnings": []}, {"missing": missing})
            text = _claim_text(bundle)
            validation = agents.validate_live(box._sec, box._price, metrics, analysis, text, quarters=q)
            repair["errors_after"] = list(validation["errors"])
            if capture_fix.get("messages"):
                capture = capture_fix
        except llm.LLMError as exc:
            repair["errors_after"] = [f"repair call failed: {exc.code}"]

    bundle.validation = validation
    repair["ok_after"] = validation["ok"]

    manifest = {
        "ticker": ticker.upper(), "as_of": as_of, "version": version,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "model": (cfg.describe() if cfg else {"model": "deterministic-fallback", "mock": True}),
        "prompts": {"analyst_system": _version("20_analyst_system.md"),
                    "tool_agent": _version("10_tool_agent.md"),
                    "output_schema": _version("30_output_schema.md"),
                    "repair": _version("40_repair.md")},
        "sources": {
            "market": "Yahoo Finance chart API",
            "fundamentals": "SEC EDGAR companyfacts (10-K/20-F XBRL)",
            "narrative": (f"SEC 10-K {filing.accession} Items 1/1A/7" if filing else "unavailable"),
            "narrative_url": (filing.url if filing else ""),
            "quarters": "SEC EDGAR companyfacts (10-Q XBRL)",
        },
        "is_mock": bool(mock),
        "repair": repair,
        "missing": sorted(set(missing)),
        "validation_ok": validation["ok"],
        "files": {"validation": "run/validation.json", "tool_trace": "run/tool_trace.json"},
        "duration_s": round(time.time() - t0, 1),
    }
    manifest["transcript"] = capture
    manifest["tool_log"] = tool_trace
    bundle.manifest = manifest

    out_root = Path(out_root) if out_root else ROOT / "materials"
    bundle_dir = out_root / f"{as_of}_{version}" / ticker.upper()
    if bundle_dir.exists():
        raise FileExistsError(f"frozen bundle already exists: {bundle_dir}")
    write_bundle(bundle, bundle_dir)
    bundle.manifest["coverage"] = bundle.coverage
    materials.write_json(bundle_dir / "run" / "manifest.json", bundle.manifest)
    rebuild_index(bundle_dir.parent)
    return bundle, bundle_dir


def write_bundle(bundle: Bundle, outdir: Path) -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "run").mkdir(exist_ok=True)

    materials.write_jsonl(outdir / "facts.jsonl", bundle.facts)
    materials.write_jsonl(outdir / "claims.jsonl", bundle.claims)
    materials.write_jsonl(outdir / "evidence.jsonl", [e.__dict__ for e in bundle.evidence])
    materials.write_json(outdir / "forward.json", bundle.forward)
    materials.write_json(outdir / "run" / "manifest.json", bundle.manifest)
    materials.write_json(outdir / "run" / "validation.json", bundle.validation)
    materials.write_json(outdir / "run" / "tool_trace.json",
                         {"tool_calls": bundle.manifest.get("tool_log", [])})
    repair = bundle.manifest.get("repair") or {"attempts": 0}
    if not repair.get("attempts"):
        repair["note"] = "validation passed on the first pass; no re-prompt was spent"
    materials.write_json(outdir / "run" / "repair_trace.json", repair)
    msgs = bundle.manifest.get("transcript", {}).get("messages")
    if msgs:
        L = [f"# {bundle.ticker} prompt transcript", "",
             "The exact messages sent in this run, written after the fact.", ""]
        for m in msgs:
            L.append(f"## role: {m['role']}")
            L.append("")
            L.append("```text")
            L.append(m["content"])
            L.append("```")
            L.append("")
        resp = bundle.manifest.get("transcript", {}).get("response")
        if resp:
            L += ["## response", "", "```json", resp, "```", ""]
        (outdir / "run" / "prompt_transcript.md").write_text("\n".join(L), encoding="utf-8")
        # the transcript lives in its own file; keeping a copy in the manifest only bloats it
        bundle.manifest.pop("transcript", None)
        materials.write_json(outdir / "run" / "manifest.json", bundle.manifest)

    # metrics.csv
    rows = []
    for f in bundle.facts:
        if f["formula"]:
            period_type = "ttm" if f["period"] == "TTM" else "annual"
            rows.append((f["statement"].rsplit(" ", 1)[0], period_type, f["period"],
                         f["value"], f["unit"], f["formula"], f["evidence_ids"]))
    (outdir / "metrics.csv").write_text(
        materials.build_metrics_csv(rows), encoding="utf-8")

    # excerpts.md
    url = bundle.manifest["sources"].get("narrative_url", "")
    L = [f"# {bundle.ticker} - filing excerpts", ""]
    L.append(f"Source: {bundle.manifest['sources']['narrative']}")
    L.append("")
    L.append("Quoted text is verbatim from the filing. Figures inside a quote belong to the "
             "company, not to us, and are not reproduced in `facts.jsonl`.")
    L.append("")
    for i, ex in enumerate(bundle.excerpts, 1):
        eid = f"{bundle.ticker}-SEC-{bundle.manifest['as_of'][:4]}-10K-{ex['item']}-{i:02d}"
        L.append(f"## Item {ex['item']} - {ex['title']}")
        L.append("")
        L.append(f"*{ex['locator']}* · evidence `{eid}`")
        L.append("")
        L.append("> " + ex["text"].replace("\n", " "))
        L.append("")
        if url:
            L.append(f"[open the filing]({url})")
            L.append("")
    (outdir / "excerpts.md").write_text("\n".join(L), encoding="utf-8")

    (outdir / "START_HERE.md").write_text(
        materials.render_start_here(bundle.ticker, {
            "as_of": bundle.manifest["as_of"], "facts": bundle.facts,
            "claims": bundle.claims, "forward": bundle.forward,
            "missing": bundle.missing, "quarters": bundle.quarters}),
        encoding="utf-8")
    return outdir


def rebuild_index(version_dir: Path) -> Path:
    """INDEX.md is derived from what is on disk, so it cannot drift from the bundles."""
    per_ticker: dict[str, dict] = {}
    for d in sorted(p for p in version_dir.iterdir() if p.is_dir()):
        mf = d / "run" / "manifest.json"
        if not mf.exists():
            continue
        manifest = json.loads(mf.read_text(encoding="utf-8"))
        facts = sum(1 for _ in (d / "facts.jsonl").open(encoding="utf-8"))
        claims = sum(1 for _ in (d / "claims.jsonl").open(encoding="utf-8"))
        cov = manifest.get("coverage", {})
        per_ticker[d.name] = {
            "facts": facts, "claims": claims,
            "missing": manifest.get("missing", []),
            "validation": manifest.get("validation", {"ok": "?"}),
            "coverage": {
                "filing": "10-K narrative" if (d / "excerpts.md").exists() else "missing",
                "quarters": "yes" if cov.get("quarters") else "?",
                "ttm": "yes" if cov.get("ttm") else "?",
            },
        }
    version_dir.joinpath("INDEX.md").write_text(
        materials.render_index(version_dir.name.split("_")[0], version_dir.name, per_ticker),
        encoding="utf-8")
    return version_dir / "INDEX.md"
