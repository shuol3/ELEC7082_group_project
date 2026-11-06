"""一次性探测：key 是否有效、模型是否支持 tool calling 与 JSON mode。

用法：
    python check_api.py
依赖环境变量（或项目根目录 .env）：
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

    # 1) 基础连通性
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
            print(f"[WARN] tool_calls  -> 模型没有调用工具，内容: {str(msg.get('content'))[:80]!r}")
            print("       影响：阶段 A 会退回代码直接取数（仍可跑通，但演示时讲不出 function calling）")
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
        print("       影响：pipeline 会自动去掉 response_format 重试，靠 prompt 约束 JSON")

    print("\n结论：", "可以直接跑 live pipeline" if ok else "可跑，但 tool calling 不可用（演示时需说明）")
    return 0 if ok else 0


if __name__ == "__main__":
    sys.exit(main())
