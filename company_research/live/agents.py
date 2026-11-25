"""Orchestration: Data -> Analysis -> Writer, plus deterministic validation.

Stage A: the LLM fetches its own data through tool calls (real function calling)
Stage B: inject the fetched data + precomputed metrics + usable evidence IDs and demand strict JSON
Stage C: code-level validation (citations exist, metrics recompute, disclaimer present), then render
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from ..models import Evidence, Metric
from . import llm, report
from . import tools as tools_mod

ROOT = Path(__file__).resolve().parents[2]
PROMPT_DIR = Path(__file__).resolve().parents[2] / "prompts"

def _read_prompt(name: str) -> str:
    path = PROMPT_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"prompt file not found: {path} (expected under <repo>/prompts/)")
    return path.read_text(encoding="utf-8")


def _prompt_version(name: str) -> str:
    """Content hash as the version. Edit a prompt and the manifest version changes,
    so the sentence "this report used prompt v1" is actually verifiable."""
    path = PROMPT_DIR / name
    if not path.exists():
        return "missing"
    return hashlib.sha1(path.read_bytes()).hexdigest()[:8]


# ------------------------------------------------------------------ metrics


def _d(x):
    try:
        return Decimal(str(x))
    except Exception:
        return None


def _ratio(name, num, den, period, formula, eids, unit="ratio") -> Metric:
    eids = tuple(x for x in eids if x)          # a missing line item yields None; drop it
    n, dn = _d(num), _d(den)
    if n is None or dn is None or dn == 0:
        return Metric(name, None, unit, period, formula, eids, "missing")
    return Metric(name, n / dn, unit, period, formula, eids)


def compute_metrics(sec, price, quarters=None) -> list[Metric]:
    cur, prev = sec.periods[0], sec.periods[1]
    p, q = cur["period"], prev["period"]
    e = lambda slot, k: slot.get(f"{k}__eid")
    out: list[Metric] = []

    out.append(_ratio("revenue_growth", _d(cur["revenue"]) - _d(prev["revenue"]), prev["revenue"], p,
                      "(revenue_t - revenue_t-1) / revenue_t-1", [e(cur, "revenue"), e(prev, "revenue")]))
    out.append(_ratio("gross_margin", cur.get("gross_profit"), cur["revenue"], p,
                      "gross profit / revenue", [e(cur, "gross_profit"), e(cur, "revenue")]))
    out.append(_ratio("operating_margin", cur.get("operating_income"), cur["revenue"], p,
                      "operating income / revenue", [e(cur, "operating_income"), e(cur, "revenue")]))
    out.append(_ratio("net_margin", cur.get("net_income"), cur["revenue"], p,
                      "net income / revenue", [e(cur, "net_income"), e(cur, "revenue")]))
    out.append(_ratio("capex_intensity", cur.get("capex"), cur["revenue"], p,
                      "capital expenditure / revenue", [e(cur, "capex"), e(cur, "revenue")]))

    fcf = (_d(cur["operating_cash_flow"]) - _d(cur["capex"])) if (cur.get("operating_cash_flow") and cur.get("capex")) else None
    out.append(Metric("free_cash_flow", fcf, "USD", p, "operating cash flow - capex",
                      tuple(x for x in (e(cur, "operating_cash_flow"), e(cur, "capex")) if x),
                      "available" if fcf is not None else "missing"))
    out.append(_ratio("fcf_margin", fcf, cur["revenue"], p, "free cash flow / revenue",
                      [e(cur, "operating_cash_flow"), e(cur, "capex"), e(cur, "revenue")]))

    if sec.shares_outstanding and price and price.currency == getattr(sec, "currency", "USD"):
        mc = _d(price.price) * _d(sec.shares_outstanding)
        out.append(Metric("market_cap", mc, "USD", price.as_of_used, "price x shares outstanding",
                          tuple(x for x in (sec.shares_evidence_id, price.evidence[0].evidence_id) if x), "available"))
        # A fiscal-year multiple is not a trailing multiple. Name it for what it is, and only
        # call it TTM when four consecutive quarters actually exist.
        out.append(_ratio("pe_fy", mc, cur.get("net_income"), p,
                          "market cap / latest fiscal-year net income",
                          [sec.shares_evidence_id, e(cur, "net_income"), price.evidence[0].evidence_id]))
        ttm_ni = getattr(quarters, "ttm", {}).get("net_income") if quarters else None
        if ttm_ni:
            out.append(_ratio("pe_ttm", mc, ttm_ni, "TTM",
                              "market cap / trailing twelve months net income",
                              [sec.shares_evidence_id, price.evidence[0].evidence_id]))
    return out


# ------------------------------------------------------------------ stage A


def gather(cfg, ticker: str, as_of: str, box: tools_mod.Toolbox) -> list[dict]:
    """Real function calling: the model decides which tool to call."""
    msgs = [
        {"role": "system", "content": _read_prompt("10_tool_agent.md")},
        {"role": "user", "content": f"Ticker: {ticker.upper()}. As-of date: {as_of}. Collect the data now."},
    ]
    trace: list[dict] = []
    for _ in range(4):
        msg = llm.chat(cfg, msgs, tools=tools_mod.SPECS)
        calls = msg.get("tool_calls") or []
        if not calls:
            break
        msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for tc in calls:
            fn = tc.get("function", {}).get("name", "")
            try:
                args = json.loads(tc.get("function", {}).get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            res = box.call(fn, args)
            trace.append({"tool": fn, "args": args, "ok": res["ok"],
                          "error": (res.get("error") or {}).get("code")})
            msgs.append({"role": "tool", "tool_call_id": tc.get("id", ""),
                         "content": json.dumps(res, default=str)[:6000]})
    return trace


# ------------------------------------------------------------------ stage B


def _derived_block(sec, price) -> dict:
    """Derived values the model should compute but usually does not, computed here instead.

    This is not thinking for the model; it takes reproducible arithmetic off its hands.
    The model explains what the numbers mean, not what they are.
    """
    years = sec.periods
    margins = []
    for slot in years:
        m = _margins(slot)
        ocf, capex = slot.get("operating_cash_flow"), slot.get("capex")
        fcf = (ocf - capex) if isinstance(ocf, (int, float)) and isinstance(capex, (int, float)) else None
        margins.append({
            "period": slot["period"],
            "gross_margin": m.get("gross_profit"),
            "operating_margin": m.get("operating_income"),
            "net_margin": m.get("net_income"),
            "fcf": fcf,
            "fcf_margin": (fcf / slot["revenue"]) if fcf is not None and slot.get("revenue") else None,
            "capex_intensity": m.get("capex"),
        })

    yoy = []
    for cur, prev in zip(years[:-1], years[1:]):
        for k in MONEY_FIELDS:
            a, b = cur.get(k), prev.get(k)
            if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b:
                yoy.append({"field": k, "from": prev["period"], "to": cur["period"],
                            "delta_usd": a - b, "delta_pct": (a - b) / b})
    bps = []
    for newer, older in zip(margins[:-1], margins[1:]):
        for k in ("gross_margin", "operating_margin", "net_margin", "fcf_margin", "capex_intensity"):
            a, b = newer.get(k), older.get(k)
            if a is not None and b is not None:
                bps.append({"field": k, "from": older["period"], "to": newer["period"],
                            "change_bps": (a - b) * 10000})
    return {"margins_by_year": margins, "yoy_changes": yoy, "margin_changes_bps": bps,
            "note": "Pre-computed for you. Quote these directly; do not re-derive by hand."}


def _data_block(ticker, as_of, box, metrics) -> dict:
    fused = box.fused()
    fused["ticker"] = ticker.upper()
    fused["metrics"] = [
        {"name": m.name, "value": (float(m.value) if m.value is not None else None),
         "unit": m.unit, "period": m.period, "formula": m.formula, "evidence_ids": list(m.evidence_ids)}
        for m in metrics
    ]
    fused["derived"] = _derived_block(box._sec, box._price)
    fused["provided_evidence_ids"] = [ev.evidence_id for ev in box.all_evidence()]
    fused["note"] = ("All monetary values are raw USD. Ratios are fractions (0.488 = 48.8%). "
                     "Cite only provided_evidence_ids. You MAY compute derived figures "
                     "(differences, growth rates, margins, bps changes) from these values — "
                     "the validator recomputes them and rejects anything it cannot reproduce.")
    return fused


def _clean_citations(obj):
    """Collapse the model's habitual duplicate [X]. [X] into [X]; cosmetic only."""
    if isinstance(obj, str):
        s = re.sub(r"\[([A-Z0-9\-]+)\]\s*\.?\s*\[\1\]", r"[\1]", obj)
        return re.sub(r"\[([A-Z0-9\-]+)\]\s+\[\1\]", r"[\1]", s)
    if isinstance(obj, list):
        return [_clean_citations(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _clean_citations(v) for k, v in obj.items()}
    return obj


def analyze(cfg, ticker, as_of, box, metrics, previous: dict | None = None,
            errors: list[str] | None = None) -> dict:
    block = _data_block(ticker, as_of, box, metrics)
    user = (
        "DATA BLOCK (authoritative — every number you may use is here):\n"
        + json.dumps(block, indent=2, default=str)
        + "\n\nReturn JSON with exactly these keys:\n" + _read_prompt("30_output_schema.md")
    )
    msgs = [{"role": "system", "content": _read_prompt("20_analyst_system.md")},
            {"role": "user", "content": user}]
    if previous is not None:
        msgs += [
            {"role": "assistant", "content": json.dumps(previous, ensure_ascii=False)},
            {"role": "user", "content":
                _read_prompt("40_repair.md").replace(
                    "{errors}", "\n- ".join(errors or []))},
        ]
    try:
        msg = llm.chat(cfg, msgs, response_format={"type": "json_object"})
    except llm.LLMError as exc:
        if exc.code != "BAD_REQUEST":  # some providers reject response_format
            raise
        msg = llm.chat(cfg, msgs)
    return _clean_citations(llm.parse_json_content(msg.get("content", "")))


# ------------------------------------------------------------------ stage C


BRACKET_RE = re.compile(r"[\[<]([^\]>]+)[\]>]")
ID_RE = re.compile(r"[A-Z]{1,6}(?:-[A-Z0-9]+)+")


def _cited_ids(text: str) -> list[str]:
    """Extract every cited ID. Must accept [ID1, ID2] and the <ID> form,
    otherwise swapping brackets is enough to dodge validation (GLM does write <NVDA-YF-...>)."""
    out: list[str] = []
    for group in BRACKET_RE.findall(text):
        for token in group.split(","):
            token = token.strip()
            if ID_RE.fullmatch(token):
                out.append(token)
    return out


MONEY_FIELDS = ("revenue", "gross_profit", "operating_income", "net_income",
                "operating_cash_flow", "capex")
MARGIN_FIELDS = ("gross_profit", "operating_income", "net_income",
                 "operating_cash_flow", "capex")


def _margins(slot: dict) -> dict[str, float]:
    """Every ratio for one fiscal year (revenue is always the denominator)."""
    r = slot.get("revenue")
    if not isinstance(r, (int, float)) or not r:
        return {}
    return {k: float(slot[k]) / float(r) for k in MARGIN_FIELDS
            if isinstance(slot.get(k), (int, float))}


def _bounds(sec, price, metrics, quarters=None):
    """The three whitelists: money, percentages, basis points.

    Three kinds of number are allowed:
      1) reported values (each line item, each year)
      2) derived values: year-over-year deltas and growth, same-year ratios, ratio moves in bps
      3) the metrics this code precomputed
    Forecasts are NOT allowed: a forecast is an assumption, not a fact.

    An earlier version allowed only (3), so the model could not do any arithmetic at all.
    """
    unit_scale = {"T": 1e12, "B": 1e9, "M": 1e6, "": 1.0}

    series: dict[str, list[float]] = {k: [] for k in MONEY_FIELDS}
    for slot in sec.periods:
        for k in MONEY_FIELDS:
            v = slot.get(k)
            if isinstance(v, (int, float)):
                series[k].append(float(v))

    money: set[float] = {v for vs in series.values() for v in vs}
    pct: set[float] = set()
    bps: set[float] = set()

    # same line item across years: deltas and growth
    for vs in series.values():
        for a, b in zip(vs[:-1], vs[1:]):
            d = a - b
            money.add(abs(d))
            if b:
                g = d / b * 100
                pct.update({g, abs(g)})

    # per-year ratios (gross, net, FCF margin...) and their year-over-year bps moves
    per_year = [_margins(s) for s in sec.periods]
    for m in per_year:
        pct.update(m.values())
        pct.update({v * 100 for v in m.values()})
    for newer, older in zip(per_year[:-1], per_year[1:]):
        for k, v in newer.items():
            if k in older:
                bps.add(abs(v - older[k]) * 10000)

    # metrics precomputed by this code
    money |= {float(m.value) for m in metrics if m.unit == "USD" and m.value is not None}
    pre = [float(m.value) for m in metrics
           if m.unit == "ratio" and m.value is not None and abs(float(m.value)) < 10]
    pct |= {v * 100 for v in pre}

    # quarterly series: every reported value, every within-period ratio, and the
    # quarter-over-quarter moves. Bounded by what the filings actually contain.
    if quarters is not None:
        series = list(getattr(quarters, "single", []) or [])
        ttm = getattr(quarters, "ttm", {}) or {}
        ytd = list(getattr(quarters, "ytd", []) or [])

        for q_ in series:
            for v in getattr(q_, "values", {}).values():
                if isinstance(v, (int, float)):
                    money.add(float(v))
        for v in ttm.values():
            if isinstance(v, (int, float)):
                money.add(float(v))
        for row in ytd:
            for v in (row.get("values") or {}).values():
                if isinstance(v, (int, float)):
                    money.add(float(v))

        def margin_row(vals):
            rev = vals.get("revenue")
            if not rev:
                return {}
            return {k: vals[k] / rev for k in
                    ("gross_profit", "operating_income", "net_income", "capex") if vals.get(k)}

        q_rows = [margin_row(getattr(q_, "values", {}) or {}) for q_ in series]
        for row in q_rows:
            pct.update(row.values())
            pct.update({v * 100 for v in row.values()})
        for newer, older in zip(q_rows[:-1], q_rows[1:]):
            for k, v in newer.items():
                if k in older:
                    bps.add(abs(v - older[k]) * 10000)
                    pct.add(abs(v - older[k]) * 100)

        ttm_row = margin_row(ttm)
        pct.update(ttm_row.values())
        pct.update({v * 100 for v in ttm_row.values()})

        # year-over-year growth: same span, one year apart
        for span in ("H1", "9M"):
            rows = [r for r in ytd if r.get("span") == span]
            for a, b in zip(rows[:-1], rows[1:]):
                for k in ("revenue", "operating_income", "net_income"):
                    va, vb = (a.get("values") or {}).get(k), (b.get("values") or {}).get(k)
                    if va and vb:
                        g = (va - vb) / vb * 100
                        pct.update({g, abs(g)})
                ra, rb = margin_row(a.get("values") or {}), margin_row(b.get("values") or {})
                for k, v in ra.items():
                    if k in rb:
                        bps.add(abs(v - rb[k]) * 10000)

        # quarter over quarter and year over year growth inside the single series
        for i in range(len(series) - 1):
            a, b = series[i].values, series[i + 1].values
            for k in ("revenue", "operating_income", "net_income"):
                if a.get(k) and b.get(k):
                    g = (a[k] - b[k]) / b[k] * 100
                    pct.update({g, abs(g)})

    # price and market cap
    money |= {float(v) for v in (price.price, price.high_52w, price.low_52w) if v}
    if price.change_30d is not None:
        pct.add(price.change_30d * 100)
        bps.add(abs(price.change_30d) * 10000)

    return money, pct, bps, unit_scale


def _num_ok(value: float, allowed, tol_abs: float, tol_rel: float) -> bool:
    return any(abs(value - a) <= max(abs(a) * tol_rel, tol_abs) for a in allowed)


def _sentence_supported(sentence: str, money, pct, bps, unit_scale) -> bool:
    for mo in re.finditer(r"\$\s?([\d,]+(?:\.\d+)?)\s?([TBM])?", sentence):
        base = float(mo.group(1).replace(",", ""))
        suffix = mo.group(2)
        cands = [base * unit_scale[suffix]] if suffix else [base * s for s in (1.0, 1e3, 1e6, 1e9, 1e12)]
        if not any(_num_ok(c, money, 1.0, 0.01) for c in cands):
            return False
    for mo in re.finditer(r"([-−]?[\d.]+)\s?%", sentence):
        try:
            p = float(mo.group(1).replace("−", "-"))
        except ValueError:
            continue
        if not _num_ok(p, pct, 0.2, 0.01):
            return False
    for mo in re.finditer(r"([-−]?[\d,.]+)\s?(bps|basis points)", sentence, re.I):
        try:
            b = float(mo.group(1).replace(",", "").replace("−", "-"))
        except ValueError:
            continue
        if not _num_ok(abs(b), bps, 1.0, 0.02):
            return False
    return True


def redact(analysis, sec, price, metrics, quarters=None):
    """Last line of defence: delete sentences carrying unverified figures.

    Better to say one sentence less than to ship a fabricated number.
    """
    money, pct, bps, unit_scale = _bounds(sec, price, metrics, quarters)
    removed = [0]

    def fix(text: str) -> str:
        if not isinstance(text, str):
            return text
        keep = []
        for s in re.split(r"(?<=[.!?])\s+", text):
            if _sentence_supported(s, money, pct, bps, unit_scale):
                keep.append(s)
            else:
                removed[0] += 1
        return " ".join(keep).strip() or "data unavailable"

    def walk(obj):
        if isinstance(obj, str):
            return fix(obj)
        if isinstance(obj, list):
            return [walk(x) for x in obj]
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                out[k] = walk(v) if k != "missing_data" else v
            return out
        return obj

    return walk(analysis), removed[0]


def validate_live(sec, price, metrics, analysis: dict, text: str, quarters=None) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    ids = {ev.evidence_id: ev.value for ev in sec.evidence + price.evidence}

    # V1 every cited ID must exist
    for tag in set(_cited_ids(text)):
        if tag not in ids:
            errors.append(f"V1 report cites unknown evidence [{tag}]")

    # V2 the evidence behind each metric must exist
    for m in metrics:
        for eid in m.evidence_ids:
            if eid not in ids:
                errors.append(f"V2 metric {m.name} cites unknown evidence [{eid}]")

    # V3 recompute from the raw evidence and compare with the computed metric
    cur, prev = sec.periods[0], sec.periods[1]
    val = lambda slot, k: ids.get(slot.get(f"{k}__eid") or "")
    recompute = {
        "revenue_growth": lambda: (val(cur, "revenue") - val(prev, "revenue")) / val(prev, "revenue"),
        "gross_margin": lambda: val(cur, "gross_profit") / val(cur, "revenue"),
        "operating_margin": lambda: val(cur, "operating_income") / val(cur, "revenue"),
        "net_margin": lambda: val(cur, "net_income") / val(cur, "revenue"),
        "capex_intensity": lambda: val(cur, "capex") / val(cur, "revenue"),
        "fcf_margin": lambda: (val(cur, "operating_cash_flow") - val(cur, "capex")) / val(cur, "revenue"),
    }
    for m in metrics:
        fn = recompute.get(m.name)
        if not fn or m.value is None:
            continue
        try:
            expect = fn()
        except (ZeroDivisionError, TypeError):
            continue
        if abs(float(m.value) - expect) > 1e-6:
            errors.append(f"V3 metric {m.name}: reported {float(m.value):.6f} != recomputed {expect:.6f}")

    # V4 disclaimer
    if "not investment advice" not in text.lower():
        errors.append("V4 report missing 'not investment advice' disclaimer")

    # V5 numbers in the narrative must appear in the data block (soft check)
    data_nums: set[str] = set()
    for m in metrics:
        if m.value is None:
            continue
        v = float(m.value)
        data_nums |= {f"{v:.2f}", f"{v:.1f}"}
        if m.unit == "ratio" and abs(v) < 10:
            data_nums |= {f"{v * 100:.1f}", f"{v * 100:.2f}"}
        if m.unit == "USD":                      # prose usually writes 96.7B
            data_nums |= {f"{v / 1e9:.1f}", f"{v / 1e9:.2f}", f"{v / 1e6:.1f}"}
    for slot in sec.periods:
        for k, v in slot.items():
            if k.endswith("__eid") or k.endswith("__tag") or k.endswith("__accn") or not isinstance(v, (int, float)):
                continue
            data_nums |= {f"{v / 1e9:.1f}", f"{v / 1e9:.2f}"}
    for scalar in (price.price, price.high_52w, price.low_52w):
        if scalar:
            data_nums |= {f"{scalar:.1f}", f"{scalar:.2f}"}
    if price.change_30d is not None:
        data_nums |= {f"{price.change_30d * 100:.1f}"}
    # derived values belong in the whitelist too, or correct yoy/bps citations get flagged
    derived = _derived_block(sec, price)
    for item in derived["yoy_changes"]:
        data_nums |= {f"{abs(item['delta_usd']) / 1e9:.1f}", f"{abs(item['delta_usd']) / 1e9:.2f}"}
        data_nums |= {f"{abs(item['delta_pct']) * 100:.1f}", f"{abs(item['delta_pct']) * 100:.2f}"}
    for item in derived["margin_changes_bps"]:
        data_nums |= {f"{abs(item['change_bps']):.0f}", f"{abs(item['change_bps']):.1f}"}
    for row in derived["margins_by_year"]:
        for k in ("gross_margin", "operating_margin", "net_margin", "fcf_margin", "capex_intensity"):
            v = row.get(k)
            if v is not None:
                data_nums |= {f"{abs(v) * 100:.1f}", f"{abs(v) * 100:.2f}"}
        if row.get("fcf"):
            data_nums |= {f"{abs(row['fcf']) / 1e9:.1f}", f"{abs(row['fcf']) / 1e9:.2f}"}
    for s in re.findall(r"\b\d+\.\d{1,2}\b", re.sub(r"(?<=\d),(?=\d{3})", "", str(analysis))):
        if s not in data_nums:
            warnings.append(f"V5 number {s} in narrative not found in data block (manual check)")

    # V6 money / percentages / bps must fall inside {reported} U {recomputable}
    allowed_money, allowed_pct, allowed_bps, unit_scale = _bounds(sec, price, metrics, quarters)

    for mo in re.finditer(r"\$\s?([\d,]+(?:\.\d+)?)\s?([TBM])?", text):
        base = float(mo.group(1).replace(",", ""))
        suffix = mo.group(2)
        candidates = [base * unit_scale[suffix]] if suffix else [base * s for s in (1.0, 1e3, 1e6, 1e9, 1e12)]
        if not any(_num_ok(c, allowed_money, 1.0, 0.01) for c in candidates):
            errors.append(f"V6 unsupported dollar figure {mo.group(0)!r} — not derivable from the data")

    for mo in re.finditer(r"([-−]?[\d.]+)\s?%", text):
        try:
            p = float(mo.group(1).replace("−", "-"))
        except ValueError:
            continue
        if not _num_ok(p, allowed_pct, 0.2, 0.01):
            errors.append(f"V6 unsupported percentage {mo.group(0)!r} — not derivable from the data")

    for mo in re.finditer(r"([-−]?[\d,.]+)\s?(bps|basis points)", text, re.I):
        try:
            b = float(mo.group(1).replace(",", "").replace("−", "-"))
        except ValueError:
            continue
        if not _num_ok(abs(b), allowed_bps, 1.0, 0.02):
            errors.append(f"V6 unsupported figure {mo.group(0)!r} — not derivable from the data")

    # V8 direction: the text says improved while the figure fell (or the reverse).
    # Only judge when the sentence names the year of the comparison, otherwise the same
    # sentence gets checked against every pair and contradicts itself.
    UP = ("expan", "improv", "rose", "rise", "widen", "higher", "gain")
    DOWN = ("contract", "declin", "fell", "fall", "narrow", "lower", "compress", "shrink")
    NAMES = {"gross_margin": "gross margin", "operating_margin": "operating margin",
             "net_margin": "net margin", "fcf_margin": "free cash flow margin",
             "capex_intensity": "capex intensity"}
    sentences = re.split(r"(?<=[.!?])\s+", text)
    newest_pair = derived["margin_changes_bps"][0]["to"] if derived["margin_changes_bps"] else None
    seen_v8: set[str] = set()
    for item in derived["margin_changes_bps"]:
        label = NAMES.get(item["field"])
        if not label or abs(item["change_bps"]) < 50:
            continue
        target_year = item["to"].replace("FY", "")
        for sentence in sentences:
            s = sentence.lower()
            if label not in s:
                continue
            years = set(re.findall(r"\b(20\d{2})\b", s))
            if years:
                if target_year not in years:      # the sentence is about another year
                    continue
            elif item["to"] != newest_pair:       # no year given, judge the newest pair only
                continue
            said_up = any(w in s for w in UP)
            said_down = any(w in s for w in DOWN)
            if said_up and not said_down and item["change_bps"] < 0:
                seen_v8.add(f"V8 {label} actually FELL {abs(item['change_bps']):.0f} bps "
                            f"({item['from']}->{item['to']}) but the text says it improved")
            if said_down and not said_up and item["change_bps"] > 0:
                seen_v8.add(f"V8 {label} actually ROSE {abs(item['change_bps']):.0f} bps "
                            f"({item['from']}->{item['to']}) but the text says it declined")
    warnings.extend(sorted(seen_v8))

    return {"ok": not errors, "errors": errors, "warnings": warnings[:12]}


# ------------------------------------------------------------------ offline fallback


def _mock_analysis(ticker: str, sec, price, metrics) -> dict:
    """Deterministic fallback for when the network or the API dies, so a demo survives.

    Every figure still comes from real data; only the narrative is templated.
    A missing line item must degrade to "data unavailable" instead of crashing (BABA has no GrossProfit).
    """
    cur, prev = sec.periods[0], sec.periods[1]
    by = {m.name: m for m in metrics}
    ccy = getattr(sec, "currency", "USD")

    def pct(name_: str) -> str:
        m = by.get(name_)
        return f"{float(m.value) * 100:.1f}%" if m and m.value is not None else "data unavailable"

    def money(v) -> str:
        return f"{v / 1e9:,.1f}B {ccy}" if isinstance(v, (int, float)) else "data unavailable"

    def eid(slot: dict, key: str) -> str:
        v = slot.get(f"{key}__eid")
        return f"[{v}]" if v else ""

    pe = by.get("pe_ttm")
    pe_s = f"P/E {float(pe.value):.1f}" if pe and pe.value is not None else "P/E data unavailable"
    price_id = price.evidence[0].evidence_id

    return {
        "summary": (
            f"{sec.name} reported {cur['period']} revenue of {money(cur.get('revenue'))}, "
            f"with revenue growth of {pct('revenue_growth')} year over year "
            f"{eid(cur, 'revenue')} {eid(prev, 'revenue')}. Gross margin was {pct('gross_margin')} and "
            f"operating margin {pct('operating_margin')} {eid(cur, 'gross_profit')} "
            f"{eid(cur, 'operating_income')}. The stock closed at {price.price:,.2f} "
            f"{price.currency} on {price.as_of_used} [{price_id}], with {pe_s}. "
            f"(Deterministic fallback narrative — model output unavailable.)"
        ),
        "confidence": "low",
        "company_overview": (
            f"{sec.name} files with the SEC under CIK {sec.cik}. The latest annual report in scope is "
            f"the {getattr(sec, 'form', '10-K')} filed {cur['filed']} covering {cur['period']} "
            f"{eid(cur, 'revenue')}. Industry positioning requires transcript and peer data that "
            f"this prototype does not yet collect, so it is marked data unavailable."
        ),
        "business_drivers": [{"text": f"Revenue base of {money(cur.get('revenue'))} in {cur['period']}.",
                              "evidence": [cur["revenue__eid"]] if cur.get("revenue__eid") else []}],
        "price_comment": (
            f"Close {price.price:,.2f} on {price.as_of_used} [{price_id}]; 52-week range "
            f"{price.low_52w:,.2f}-{price.high_52w:,.2f}." if price.high_52w else "data unavailable"
        ),
        "financial_comment": (
            f"Operating income of {money(cur.get('operating_income'))} on revenue of "
            f"{money(cur.get('revenue'))} implies an operating margin of {pct('operating_margin')} "
            f"{eid(cur, 'operating_income')} {eid(cur, 'revenue')}."
            if cur.get("operating_income") is not None else "data unavailable"
        ),
        "valuation": f"{pe_s} based on market capitalisation over {cur['period']} net income.",
        "scenarios": {
            "bull": "Margin expansion continues and free cash flow grows faster than revenue.",
            "base": f"Revenue growth near {pct('revenue_growth')} persists with stable margins.",
            "bear": "Growth decelerates and margin compression offsets revenue gains.",
        },
        "catalysts": [],
        "risks": [{"text": "Prototype lacks transcript and peer data, so competitive risk is unassessed.",
                   "type": "data", "evidence": []}],
        "missing_data": (["earnings call transcripts", "peer valuation multiples", "quarterly detail"]
                         + [f"{k} (not tagged by filer)" for k in ("gross_profit",)
                            if cur.get(k) is None]),
    }


# ------------------------------------------------------------------ entry point


@dataclass
class RunResult:
    report_path: Path
    json_path: Path
    validation: dict
    manifest: dict
    pdf_path: Path | None = None


def run(ticker: str, as_of: str, out_dir: Path | str | None = None,
        cfg: llm.LLMConfig | None = None, mock: bool = False,
        make_pdf: bool = False) -> RunResult:
    t0 = time.time()
    mock = mock or os.environ.get("LLM_MOCK") == "1"
    cfg = None if mock else (cfg or llm.LLMConfig.from_env())
    run_id = f"{datetime.now().strftime('%Y%m%dT%H%M%S')}_{ticker.upper()}"
    out_dir = Path(out_dir) if out_dir else ROOT / "outputs" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    box = tools_mod.Toolbox(as_of=as_of)

    # Stage A: tool calling (real function calling; in mock mode the code calls the tools itself)
    trace = [] if mock else gather(cfg, ticker, as_of, box)
    if mock or box._price is None:
        box.call("get_price", {"ticker": ticker})
    if mock or box._sec is None:
        box.call("get_financials", {"ticker": ticker, "years": 3})
    if box._price is None or box._sec is None:
        raise RuntimeError("data acquisition failed: " + json.dumps(box.log, ensure_ascii=False))

    metrics = compute_metrics(box._sec, box._price)

    # Stages B + C: structured analysis -> validate -> on failure rewrite with the errors (max 2 rounds)
    manifest = {
        "run_id": run_id,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "ticker": ticker.upper(), "as_of": as_of,
        "llm": (cfg.describe() if cfg else {"model": "deterministic-fallback", "mock": True}),
        "prompts": {"analyst_system": _prompt_version("20_analyst_system.md"),
                    "tool_agent": _prompt_version("10_tool_agent.md"),
                    "output_schema": _prompt_version("30_output_schema.md"),
                    "repair": _prompt_version("40_repair.md")},
        "sources": {"market": "Yahoo Finance chart API", "fundamentals": "SEC EDGAR companyfacts (10-K)"},
        "price_date_used": box._price.as_of_used,
        "latest_filing": f"{box._sec.form} filed {box._sec.periods[0]['filed']}",
        "tool_calls": trace or box.log,
        "duration_s": round(time.time() - t0, 1),
    }
    analysis, validation, text = None, None, ""
    prev, errs = None, None
    attempts = 0
    for attempt in range(2):
        attempts = attempt + 1
        analysis = _mock_analysis(ticker, box._sec, box._price, metrics) if mock else \
            analyze(cfg, ticker, as_of, box, metrics, previous=prev, errors=errs)
        text = report.render(ticker, as_of, box._price, box._sec, metrics, analysis, manifest,
                             {"ok": True, "errors": [], "warnings": []})
        validation = validate_live(box._sec, box._price, metrics, analysis, text)
        if validation["ok"] or mock:
            break
        prev, errs = analysis, validation["errors"]
    manifest["repair_attempts"] = attempts - 1
    manifest["duration_s"] = round(time.time() - t0, 1)   # measured at the end, not at manifest creation
    if cfg is not None:
        manifest["llm"] = cfg.describe()   # record the model that actually answered (may be a fallback)

    # still failing after one rewrite -> delete the unverified sentences, never ship a fabricated figure
    if not validation["ok"] and not mock:
        analysis, removed = redact(analysis, box._sec, box._price, metrics)
        text = report.render(ticker, as_of, box._price, box._sec, metrics, analysis, manifest,
                             {"ok": True, "errors": [], "warnings": []})
        validation = validate_live(box._sec, box._price, metrics, analysis, text)
        manifest["redacted_sentences"] = removed
        if validation["ok"] and removed:
            validation["warnings"].insert(
                0, f"redacted {removed} sentence(s) containing figures the data cannot support")
    # Deliverable: one report per company, <=10 A4 pages. Render once to count pages; over the cap is a V7 error.
    text = report.render(ticker, as_of, box._price, box._sec, metrics, analysis, manifest, validation)
    pdf_path = None
    pdf_mod = None
    if make_pdf:
        from . import pdf as pdf_mod
        preview = out_dir / "_preview.pdf"
        try:
            pdf_mod.render_pdf(text, preview, f"{ticker.upper()} equity research")
            pages = pdf_mod.count_pages(preview)
            manifest["pdf_pages"] = pages
            if pages is None:
                validation["warnings"].append("V7 page count not verified (pypdf not installed)")
            elif pages > 10:
                validation["errors"].append(f"V7 report is {pages} page(s) — exceeds the 10-page A4 cap")
                validation["ok"] = False
        except RuntimeError as exc:
            # a PDF failure must not discard the work: still write the Markdown and record it
            validation["warnings"].append(f"V7 PDF not generated: {str(exc)[:120]}")
            make_pdf = False
        finally:
            preview.unlink(missing_ok=True)
        text = report.render(ticker, as_of, box._price, box._sec, metrics, analysis, manifest, validation)

    report_path = out_dir / f"{ticker.upper()}_{as_of}_report.md"
    json_path = out_dir / f"{ticker.upper()}_{as_of}_research.json"
    report_path.write_text(text, encoding="utf-8")
    if make_pdf:
        pdf_path = out_dir / f"{ticker.upper()}_{as_of}_report.pdf"
        pdf_mod.render_pdf(text, pdf_path, f"{ticker.upper()} equity research")
    json_path.write_text(json.dumps({
        "analysis": analysis, "manifest": manifest, "validation": validation,
        "metrics": [{"name": m.name, "value": (float(m.value) if m.value is not None else None),
                     "unit": m.unit, "period": m.period, "evidence_ids": list(m.evidence_ids)}
                    for m in metrics],
    }, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return RunResult(report_path, json_path, validation, manifest, pdf_path)


# ------------------------------------------------------------------ materials analysis


def _mock_claims(ticker, box, metrics, excerpts) -> dict:
    """Deterministic stand-in: one claim per headline metric, so the pipeline can run offline."""
    claims = []
    for m in metrics[:6]:
        if m.value is None:
            continue
        val = f"{float(m.value) * 100:.2f}%" if m.unit == "ratio" else f"{float(m.value):,.0f}"
        claims.append({"text": f"{m.name} {m.period} is {val}.",
                       "type": "fact", "evidence": list(m.evidence_ids), "confidence": "high"})
    for e in excerpts[:2]:
        claims.append({"text": e["text"][:240], "type": "fact", "evidence": [], "confidence": "low"})
    return {"claims": claims, "scenarios": {}, "catalysts": [], "missing_data": []}


def analyze_materials(cfg, ticker, as_of, box, metrics, quarters, excerpts, allowed_ids,
                      mock: bool = False, capture: dict | None = None,
                      previous: dict | None = None, errors: list[str] | None = None) -> dict:
    if mock:
        return _mock_claims(ticker, box, metrics, excerpts)

    block = _data_block(ticker, as_of, box, metrics)
    if quarters is not None:
        block["quarters"] = {
            "single": [q.as_dict() for q in quarters.single],
            "ttm": quarters.ttm,
            "ytd": quarters.ytd[:6],
            "note": "single quarters and YTD are separate series; never add them together",
        }
    block["filing_excerpts"] = [
        {"evidence_id": f"{ticker.upper()}-SEC-{box._sec.periods[0]['period_end'][:4]}-10K-{e['item']}-{i:02d}",
         "item": e["item"], "title": e["title"], "locator": e["locator"], "text": e["text"]}
        for i, e in enumerate(excerpts, 1)
    ]
    block["provided_evidence_ids"] = sorted(allowed_ids)

    user = ("DATA BLOCK (authoritative - every number you may use is here):\n"
            + json.dumps(block, indent=2, default=str)
            + "\n\nReturn JSON with exactly these keys:\n" + _read_prompt("30_output_schema.md"))
    msgs = [{"role": "system", "content": _read_prompt("20_analyst_system.md")},
            {"role": "user", "content": user}]
    if previous is not None:
        msgs += [
            {"role": "assistant", "content": json.dumps(previous, ensure_ascii=False)},
            {"role": "user", "content": _read_prompt("40_repair.md").replace(
                "{errors}", "\n- ".join(errors or []))},
        ]
    if capture is not None:
        capture["messages"] = msgs
    try:
        msg = llm.chat(cfg, msgs, response_format={"type": "json_object"})
    except llm.LLMError as exc:
        if exc.code != "BAD_REQUEST":
            raise
        msg = llm.chat(cfg, msgs)
    if capture is not None:
        capture["response"] = msg.get("content", "")
    return _clean_citations(llm.parse_json_content(msg.get("content", "")))
