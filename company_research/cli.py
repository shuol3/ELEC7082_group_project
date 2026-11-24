"""Command-line entry point.

Default: build a frozen research-materials bundle (facts, claims, excerpts, evidence, trace).

    python -m company_research --ticker NVDA --as-of 2026-11-17
    python -m company_research --ticker NVDA --as-of 2026-11-17 --version v2
    python -m company_research --ticker NVDA --as-of 2026-11-17 --mock-llm   # no quota spent

The old report/PDF path is kept for the recording and is opt-in:

    python -m company_research --ticker NVDA --as-of 2026-11-17 --legacy-report --pdf
"""

import argparse
from pathlib import Path

from .live import llm, sources


def _materials(args, root: Path) -> int:
    from .live import pipeline

    result, outdir = pipeline.run(args.ticker, args.as_of, args.output_dir,
                                  mock=args.mock_llm, version=args.version)
    v = result.validation
    print(f"validation: {'PASS' if v['ok'] else 'FAIL'} "
          f"(errors={len(v['errors'])}, warnings={len(v['warnings'])})")
    for e in v["errors"]:
        print(f"  ERROR {e}")
    print(f"bundle:     {outdir}")
    print(f"start here: {outdir / 'START_HERE.md'}")
    print(f"facts={len(result.facts)} claims={len(result.claims)} "
          f"evidence={len(result.evidence)} excerpts={len(result.excerpts)}")
    if result.missing:
        print(f"missing:    {', '.join(result.missing)}")
    llm_info = result.manifest.get("model", {})
    served = llm_info.get("served_by")
    print(f"model:      {llm_info.get('model')}" + (f"  (fallback served: {served})" if served else ""))
    return 0 if v["ok"] else 1


def _legacy_report(args, root: Path) -> int:
    from .live import agents

    result = agents.run(args.ticker, args.as_of, args.output_dir,
                        mock=args.mock_llm, make_pdf=args.pdf)
    v = result.validation
    print(f"validation: {'PASS' if v['ok'] else 'FAIL'} "
          f"(errors={len(v['errors'])}, warnings={len(v['warnings'])})")
    for e in v["errors"]:
        print(f"  ERROR {e}")
    print(f"report: {result.report_path}")
    if result.pdf_path:
        print(f"pdf:    {result.pdf_path}  ({result.manifest.get('pdf_pages')} pages)")
    return 0 if v["ok"] else 1


def main():
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(
        description="ELEC7082 research agent - builds a frozen materials bundle (facts, claims, evidence)")
    ap.add_argument("--ticker", required=True, help="US ticker, e.g. NVDA")
    ap.add_argument("--as-of", required=True, dest="as_of", help="data cut-off date, YYYY-MM-DD")
    ap.add_argument("--output-dir", default=None,
                    help="materials root (default: <repo>/materials)")
    ap.add_argument("--version", default="v1", help="material version, creates a new frozen directory")
    ap.add_argument("--mock-llm", action="store_true",
                    help="skip the LLM and use deterministic claims (data stays real)")
    ap.add_argument("--legacy-report", action="store_true",
                    help="build the old Markdown report instead of the materials bundle")
    ap.add_argument("--pdf", action="store_true", help="with --legacy-report: also render the A4 PDF")
    args = ap.parse_args()

    llm.load_dotenv(root / ".env")
    try:
        return _legacy_report(args, root) if args.legacy_report else _materials(args, root)
    except FileExistsError as exc:
        print(f"[ERROR] {exc}")
        print("A bundle is frozen once written. Re-run with --version v2 to create a new one.")
        return 3
    except (sources.SourceError, RuntimeError, llm.LLMError) as exc:
        print(f"[ERROR] {args.ticker}: {exc}")
        print("Triage: 1) python check_api.py; 2) try another ticker; "
              "3) read the code: NO_DATA/STALE/UPSTREAM.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
