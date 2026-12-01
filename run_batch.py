"""Build a materials bundle for several companies and print a summary table.

    python run_batch.py --tickers NVDA,MSFT --as-of 2026-11-17
    python run_batch.py --tickers NVDA,MSFT --as-of 2026-11-17 --mock-llm

Each company lands in materials/<as_of>_<version>/<TICKER>/; a frozen version is never
overwritten, so a re-run needs a new --version.
"""

import argparse
import time
from pathlib import Path

from company_research.live import llm, pipeline, sources


def main() -> int:
    ap = argparse.ArgumentParser(description="Build materials bundles for several tickers")
    ap.add_argument("--tickers", required=True, help="comma separated, e.g. NVDA,MSFT")
    ap.add_argument("--as-of", required=True, dest="as_of", help="data cut-off date, YYYY-MM-DD")
    ap.add_argument("--out-dir", default="materials", help="materials root")
    ap.add_argument("--version", default="v1", help="material version directory")
    ap.add_argument("--mock-llm", action="store_true", help="deterministic claims, no quota spent")
    args = ap.parse_args()

    llm.load_dotenv(Path(__file__).resolve().parent / ".env")  # cwd must not matter
    out_root = Path(__file__).resolve().parent / args.out_dir
    tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]

    rows, t_all = [], time.time()
    for ticker in tickers:
        t0 = time.time()
        try:
            bundle, outdir = pipeline.run(ticker, args.as_of, out_root,
                                          mock=args.mock_llm, version=args.version)
            v = bundle.validation
            rows.append({"ticker": ticker, "status": "PASS" if v["ok"] else "FAIL",
                         "secs": round(time.time() - t0, 1),
                         "facts": len(bundle.facts), "claims": len(bundle.claims),
                         "excerpts": len(bundle.excerpts), "errors": len(v["errors"]),
                         "note": ""})
        except FileExistsError:
            rows.append({"ticker": ticker, "status": "FROZEN", "secs": round(time.time() - t0, 1),
                         "facts": "-", "claims": "-", "excerpts": "-", "errors": "-",
                         "note": f"{args.as_of}_{args.version} already exists"})
        except (sources.SourceError, llm.LLMError, RuntimeError) as exc:
            rows.append({"ticker": ticker, "status": "ERROR", "secs": round(time.time() - t0, 1),
                         "facts": "-", "claims": "-", "excerpts": "-", "errors": "-",
                         "note": str(exc)[:60]})

    w = max(len(r["ticker"]) for r in rows)
    print(f"\n{'TICKER':<{w}}  {'STATUS':<7} {'SECS':>6} {'FACTS':>6} {'CLAIMS':>7} "
          f"{'EXCERPTS':>9} {'ERRORS':>7}  NOTE")
    print("-" * (w + 55))
    for r in rows:
        print(f"{r['ticker']:<{w}}  {r['status']:<7} {r['secs']:>6} {str(r['facts']):>6} "
              f"{str(r['claims']):>7} {str(r['excerpts']):>9} {str(r['errors']):>7}  {r['note']}")

    ok = sum(1 for r in rows if r["status"] == "PASS")
    print(f"\n{ok}/{len(rows)} bundles built in {round(time.time() - t_all, 1)}s")
    print(f"materials root: {out_root / (args.as_of + '_' + args.version)}")
    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
