"""Command-line entry point.

    python -m company_research --ticker NVDA --as-of 2026-11-17
    python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf
    python -m company_research --ticker NVDA --as-of 2026-11-17 --mock-llm   # offline fallback

One pipeline: SEC EDGAR for filings, Yahoo for prices, the LLM for structured analysis, code for validation.
`--mock-llm` swaps only the narrative for a local template; data and validation are untouched.
"""

import argparse
from pathlib import Path

from .live import agents, llm, sources


def main():
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(
        description="ELEC7082 LLM research agent — real SEC/Yahoo data + validated LLM analysis")
    ap.add_argument("--ticker", required=True, help="US ticker, e.g. NVDA")
    ap.add_argument("--as-of", required=True, dest="as_of", help="data cut-off date, YYYY-MM-DD")
    ap.add_argument("--output-dir", default=None, help="defaults to outputs/<run_id>/")
    ap.add_argument("--mock-llm", action="store_true",
                    help="skip the LLM and use the deterministic template (data stays real)")
    ap.add_argument("--pdf", action="store_true",
                    help="also render the A4 PDF and assert the 10-page cap (needs Chrome/Edge)")
    args = ap.parse_args()

    llm.load_dotenv(root / ".env")
    try:
        result = agents.run(args.ticker, args.as_of, args.output_dir,
                            mock=args.mock_llm, make_pdf=args.pdf)
    except (sources.SourceError, RuntimeError, llm.LLMError) as exc:
        print(f"[ERROR] {args.ticker}: {exc}")
        print("Triage: 1) python check_api.py to confirm key and model;"
              "2) try another ticker to isolate the data source; 3) read the code: NO_DATA/STALE/UPSTREAM.")
        raise SystemExit(2)

    v = result.validation
    print(f"validation: {'PASS' if v['ok'] else 'FAIL'} "
          f"(errors={len(v['errors'])}, warnings={len(v['warnings'])})")
    for e in v["errors"]:
        print(f"  ERROR {e}")
    for w in v["warnings"][:5]:
        print(f"  WARN  {w}")
    print(f"report: {result.report_path}")
    if result.pdf_path:
        print(f"pdf:    {result.pdf_path}  ({result.manifest.get('pdf_pages')} pages)")
    print(f"json:   {result.json_path}")
    llm_info = result.manifest["llm"]
    served = llm_info.get("served_by")
    print(f"model:  {llm_info.get('model')}" + (f"  (fallback served: {served})" if served else ""))
    raise SystemExit(0 if v["ok"] else 1)
