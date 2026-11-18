"""命令行入口。

    python -m company_research --ticker NVDA --as-of 2026-11-17
    python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf
    python -m company_research --ticker NVDA --as-of 2026-11-17 --mock-llm   # 断网兜底

只有一条流水线：SEC EDGAR 取年报、Yahoo 取行情、LLM 做结构化分析、代码做核验。
`--mock-llm` 只把叙述换成本地模板，数据与核验完全不变。
"""

import argparse
from pathlib import Path

from .live import agents, llm, sources


def main():
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(
        description="ELEC7082 LLM research agent — real SEC/Yahoo data + validated LLM analysis")
    ap.add_argument("--ticker", required=True, help="美股代码，如 NVDA")
    ap.add_argument("--as-of", required=True, dest="as_of", help="数据截止日 YYYY-MM-DD")
    ap.add_argument("--output-dir", default=None, help="默认 outputs/<run_id>/")
    ap.add_argument("--mock-llm", action="store_true",
                    help="跳过 LLM，用确定性模板叙述（数据仍真实）")
    ap.add_argument("--pdf", action="store_true",
                    help="同时导出 A4 PDF 并断言 ≤10 页（需要 Chrome/Edge）")
    args = ap.parse_args()

    llm.load_dotenv(root / ".env")
    try:
        result = agents.run(args.ticker, args.as_of, args.output_dir,
                            mock=args.mock_llm, make_pdf=args.pdf)
    except (sources.SourceError, RuntimeError, llm.LLMError) as exc:
        print(f"[ERROR] {args.ticker}: {exc}")
        print("排查顺序：1) python check_api.py 确认 key 与模型；"
              "2) 换一家公司确认是否数据源问题；3) 看报错码 NO_DATA/STALE/UPSTREAM。")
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
