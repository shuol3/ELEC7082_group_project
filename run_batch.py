"""Run several companies and print a summary table.

    python run_batch.py --tickers AAPL,MSFT,NVDA --as-of 2026-11-05
    python run_batch.py --tickers AAPL,MSFT --as-of 2026-11-05 --mock-llm

This is the starting point for the multi-company milestone: change --tickers and go.
"""

import argparse
import time
from pathlib import Path

from company_research.live import agents, llm, sources


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the research agent over several tickers")
    ap.add_argument("--tickers", required=True, help="comma separated, e.g. AAPL,MSFT")
    ap.add_argument("--as-of", required=True, dest="as_of", help="data cut-off date, YYYY-MM-DD")
    ap.add_argument("--out-dir", default="outputs", help="output root directory")
    ap.add_argument("--mock-llm", action="store_true", help="use the deterministic template instead of the LLM")
    ap.add_argument("--pdf", action="store_true", help="also render A4 PDFs and check the 10-page cap")
    args = ap.parse_args()

    llm.load_dotenv(".env")
    out_root = Path(__file__).resolve().parent / args.out_dir
    tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]

    rows, t_all = [], time.time()
    for ticker in tickers:
        t0 = time.time()
        try:
            result = agents.run(ticker, args.as_of, out_root / ticker,
                                mock=args.mock_llm, make_pdf=args.pdf)
            v = result.validation
            rows.append({
                "ticker": ticker,
                "status": "PASS" if v["ok"] else "FAIL",
                "secs": round(time.time() - t0, 1),
                "repair": result.manifest.get("repair_attempts", 0),
                "redacted": result.manifest.get("redacted_sentences", 0),
                "pages": result.manifest.get("pdf_pages", "-"),
                "errors": len(v["errors"]),
                "cmd": str(result.report_path),
            })
        except (sources.SourceError, llm.LLMError, RuntimeError) as exc:
            rows.append({"ticker": ticker, "status": "ERROR", "secs": round(time.time() - t0, 1),
                         "repair": "-", "redacted": "-", "pages": "-", "errors": "-",
                         "cmd": str(exc)[:70]})

    w = max(len(r["ticker"]) for r in rows)
    print(f"\n{'TICKER':<{w}}  {'STATUS':<6} {'SECS':>6} {'REPAIR':>7} {'REDACT':>7} {'PAGES':>6} {'ERRORS':>7}  NOTE")
    print("-" * (w + 53))
    for r in rows:
        print(f"{r['ticker']:<{w}}  {r['status']:<6} {r['secs']:>6} {str(r['repair']):>7} "
              f"{str(r['redacted']):>7} {str(r['pages']):>6} {str(r['errors']):>7}  "
              f"{r['cmd'] if r['status'] != 'PASS' else ''}")

    ok = sum(1 for r in rows if r["status"] == "PASS")
    print(f"\n{ok}/{len(rows)} passed in {round(time.time() - t_all, 1)}s")
    print("Note: REPAIR = rewrite rounds; REDACT = sentences dropped as unverifiable (both are normal self-healing)")
    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
