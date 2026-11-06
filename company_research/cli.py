import argparse
from pathlib import Path

from .pipeline import run


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="ELEC7082 LLM research agent — fixture (offline) or live (SEC EDGAR + Yahoo Finance) mode")
    parser.add_argument("--ticker", default="DEMO")
    parser.add_argument("--as-of", default="2024-12-31", help="data cut-off date, YYYY-MM-DD")
    parser.add_argument("--source", choices=["fixture", "live"], default="fixture")
    parser.add_argument("--output-dir", default=None, help="defaults to outputs/<run_id>")
    parser.add_argument("--format", choices=["markdown", "json", "both"], default="both")
    parser.add_argument("--mock-llm", action="store_true",
                        help="skip the LLM and use the deterministic fallback narrative (demo safety net)")
    args = parser.parse_args()

    if args.source == "live":
        from .live import agents, llm, sources

        llm.load_dotenv(root / ".env")
        try:
            result = agents.run(args.ticker, args.as_of, args.output_dir, mock=args.mock_llm)
        except (sources.SourceError, RuntimeError, llm.LLMError) as exc:
            print(f"[ERROR] {args.ticker}: {exc}")
            print("提示：先跑 `python check_api.py` 确认 key/模型；"
                  "数据缺失的公司（如只用 10-Q 披露的行业）当前版本不支持。")
            raise SystemExit(2)
        v = result.validation
        print(f"validation: {'PASS' if v['ok'] else 'FAIL'} "
              f"(errors={len(v['errors'])}, warnings={len(v['warnings'])})")
        for e in v["errors"]:
            print(f"  ERROR {e}")
        for w in v["warnings"][:5]:
            print(f"  WARN  {w}")
        print(f"report: {result.report_path}")
        print(f"json:   {result.json_path}")
        print(f"model:  {result.manifest['llm'].get('model')}")
        raise SystemExit(0 if v["ok"] else 1)

    fixture = root / "company_research" / "fixtures" / "sample_company.json"
    formats = ("markdown", "json") if args.format == "both" else (args.format,)
    out = args.output_dir or (root / "outputs")
    md, js = run(args.ticker.upper(), args.as_of, out, fixture, formats)
    print("validation: PASS")
    if "markdown" in formats:
        print(f"markdown: {md}")
    if "json" in formats:
        print(f"json: {js}")
