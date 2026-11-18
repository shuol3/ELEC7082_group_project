"""批量跑多家公司，打印汇总表。

    python run_batch.py --tickers AAPL,MSFT,NVDA --as-of 2026-11-05
    python run_batch.py --tickers AAPL,MSFT --as-of 2026-11-05 --mock-llm

这是"多公司"里程碑的起点：名单到手后只需要换 --tickers。
"""

import argparse
import time
from pathlib import Path

from company_research.live import agents, llm, sources


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the research agent over several tickers")
    ap.add_argument("--tickers", required=True, help="逗号分隔，如 AAPL,MSFT")
    ap.add_argument("--as-of", required=True, dest="as_of", help="数据截止日 YYYY-MM-DD")
    ap.add_argument("--out-dir", default="outputs", help="输出根目录")
    ap.add_argument("--mock-llm", action="store_true", help="用确定性模板代替 LLM 叙述")
    ap.add_argument("--pdf", action="store_true", help="同时导出 A4 PDF 并核对 10 页上限")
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
    print("说明：REPAIR = 退回重写轮次；REDACT = 被删掉的不可核实句数（都属于正常自愈）")
    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
