"""One-shot probe: is the key valid, does the model support tool calling and JSON mode.

Usage:
    python check_api.py
Reads environment variables (or .env in the project root):
    LLM_BASE_URL / LLM_API_KEY / LLM_MODEL
"""

import json
import sys

from company_research.live import llm

TOOL = [{
    "type": "function",
    "function": {
        "name": "get_price",
        "description": "get the last close price",
        "parameters": {"type": "object",
                       "properties": {"ticker": {"type": "string"}},
                       "required": ["ticker"]},
    },
}]


def main() -> int:
    llm.load_dotenv(".env")
    try:
        cfg = llm.LLMConfig.from_env()
    except llm.LLMError as exc:
        print(f"[FAIL] {exc}")
        return 2
    print(f"endpoint : {cfg.base_url}")
    print(f"model    : {cfg.model}")

    ok = True

    # 1) basic connectivity
    try:
        msg = llm.chat(cfg, [{"role": "user", "content": "Reply with exactly: OK"}])
        print(f"[OK]   chat        -> {msg.get('content', '')[:40]!r}")
    except llm.LLMError as exc:
        print(f"[FAIL] chat        -> {exc}")
        return 1

    # 2) tool calling
    try:
        msg = llm.chat(cfg, [{"role": "user", "content": "What is AAPL's price? Use the tool."}], tools=TOOL)
        calls = msg.get("tool_calls") or []
        if calls:
            name = calls[0]["function"]["name"]
            args = calls[0]["function"].get("arguments")
            print(f"[OK]   tool_calls  -> {name}({args})")
        else:
            ok = False
            print(f"[WARN] tool_calls  -> the model did not call a tool, content: {str(msg.get('content'))[:80]!r}")
            print("       effect: stage A falls back to code-side prefetch (still runs, but no function calling to show)")
    except llm.LLMError as exc:
        ok = False
        print(f"[WARN] tool_calls  -> {exc}")

    # 3) JSON mode
    try:
        msg = llm.chat(cfg, [{"role": "user", "content": 'Return JSON: {"a": 1}'}],
                       response_format={"type": "json_object"})
        parsed = llm.parse_json_content(msg.get("content", ""))
        print(f"[OK]   json_mode   -> {json.dumps(parsed)[:60]}")
    except llm.LLMError as exc:
        print(f"[WARN] json_mode   -> {exc}")
        print("       effect: the pipeline retries without response_format and relies on the prompt for JSON")

    print("\nVerdict:", "ready to run the live pipeline" if ok else "runs, but tool calling is unavailable (say so in the demo)")
    return 0 if ok else 0


if __name__ == "__main__":
    sys.exit(main())
