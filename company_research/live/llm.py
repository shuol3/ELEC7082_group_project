"""LLM 客户端：只依赖 requests，走 OpenAI 兼容的 /chat/completions。

这样同一份代码可切换（只改环境变量，不改代码）：
    Zhipu GLM      LLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4        LLM_MODEL=glm-4-flash
    Gemini         LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai  LLM_MODEL=gemini-2.5-flash
    OpenRouter     LLM_BASE_URL=https://openrouter.ai/api/v1                LLM_MODEL=deepseek/deepseek-chat-v3.1:free
    SiliconFlow    LLM_BASE_URL=https://api.siliconflow.cn/v1               LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
    DeepSeek       LLM_BASE_URL=https://api.deepseek.com/v1                 LLM_MODEL=deepseek-chat
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass

import requests


class LLMError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass
class LLMConfig:
    base_url: str
    api_key: str
    model: str
    temperature: float = 0.0
    timeout: int = 120
    max_tokens: int = 4096
    fallbacks: tuple[str, ...] = ()
    served_model: str | None = None      # 本次运行真正应答的模型（可能降级）

    @classmethod
    def from_env(cls) -> "LLMConfig":
        key = os.environ.get("LLM_API_KEY", "").strip()
        if not key:
            raise LLMError("AUTH", "缺少环境变量 LLM_API_KEY（在 .env 或 shell 里设置）")
        fb = os.environ.get("LLM_FALLBACK_MODELS", "glm-4-flash-250414,glm-z1-flash")
        return cls(
            base_url=os.environ.get("LLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4").rstrip("/"),
            api_key=key,
            model=os.environ.get("LLM_MODEL", "glm-4.7-flash"),
            temperature=float(os.environ.get("LLM_TEMPERATURE", "0")),
            timeout=int(os.environ.get("LLM_TIMEOUT", "120")),
            max_tokens=int(os.environ.get("LLM_MAX_TOKENS", "4096")),
            fallbacks=tuple(m.strip() for m in fb.split(",") if m.strip()),
        )

    @property
    def chain(self) -> tuple[str, ...]:
        """主模型 + 降级模型，去重保序。"""
        seen, out = set(), []
        for m in (self.model,) + tuple(self.fallbacks):
            if m and m not in seen:
                seen.add(m)
                out.append(m)
        return tuple(out)

    def describe(self) -> dict:
        d = {"model": self.model, "base_url": self.base_url, "temperature": self.temperature}
        if self.fallbacks:
            d["fallbacks"] = list(self.fallbacks)
        if self.served_model and self.served_model != self.model:
            d["served_by"] = self.served_model
        return d


def load_dotenv(path: str = ".env") -> None:
    """极简 .env 读取，避免引入 python-dotenv。"""
    p = os.path.join(os.getcwd(), path) if not os.path.isabs(path) else path
    if not os.path.exists(p):
        return
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def chat(cfg: LLMConfig, messages: list[dict], tools: list[dict] | None = None,
         response_format: dict | None = None, max_retries: int = 2) -> dict:
    url = f"{cfg.base_url}/chat/completions"
    payload: dict = {"messages": messages, "temperature": cfg.temperature,
                     "max_tokens": cfg.max_tokens}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    if response_format:
        payload["response_format"] = response_format
    headers = {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"}

    # 主模型 + 降级链：轮流失败才报错。免费模型常被限流（429），一条链能救整个演示。
    last = None
    for model in cfg.chain:
        payload["model"] = model
        for attempt in range(max_retries + 1):
            try:
                r = requests.post(url, headers=headers, json=payload, timeout=cfg.timeout)
            except requests.RequestException as exc:
                last = LLMError("UPSTREAM", f"{type(exc).__name__}: {exc}")
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code == 200:
                try:
                    choice = r.json()["choices"][0]
                    msg = choice["message"]
                except (KeyError, IndexError, ValueError):
                    last = LLMError("BAD_RESPONSE", f"响应结构异常: {r.text[:200]}")
                    break
                # 推理模型的思考过程也占 token，输出容易被截断成非法 JSON。
                # 截断就翻倍重试一次，别把半截 JSON 交给下游。
                if choice.get("finish_reason") == "length" and payload["max_tokens"] < 16384:
                    payload["max_tokens"] = min(payload["max_tokens"] * 2, 16384)
                    last = LLMError("TRUNCATED", f"{model}: 输出被截断，已把 max_tokens 提到 {payload['max_tokens']}")
                    continue
                cfg.served_model = model
                return msg
            if r.status_code in (429, 500, 502, 503, 504):
                rate_limited = r.status_code == 429
                last = LLMError("RATE_LIMIT" if rate_limited else "UPSTREAM",
                                f"{model}: HTTP {r.status_code}: {r.text[:160]}")
                # 免费模型的高峰 429 往往等几秒就恢复，退避太短会白白降级到弱模型
                time.sleep(6.0 * (attempt + 1) if rate_limited else 1.5 * (attempt + 1))
                continue
            if r.status_code in (401, 403):
                raise LLMError("AUTH", f"HTTP {r.status_code}: {r.text[:200]}")
            if r.status_code == 404:
                raise LLMError("BAD_MODEL", f"HTTP 404（模型名或路径不对）: {model}: {r.text[:160]}")
            raise LLMError("BAD_REQUEST", f"HTTP {r.status_code}: {r.text[:300]}")
        # 该模型重试耗尽 -> 换下一个
    raise last or LLMError("UPSTREAM", "所有模型都失败了")


def parse_json_content(content: str) -> dict:
    """清洗模型输出后解析 JSON。

    两种真实踩到的情况：
    - glm-z1-flash 会把思考过程以 <think>...</think> 直接混在 content 里，必须先剥离；
    - 有的模型仍会用 ```json 包裹。
    """
    if not content:
        raise LLMError("BAD_RESPONSE", "模型返回空内容")
    text = content.strip()
    text = re.sub(r"(?is)<(think|reasoning)>.*?</\1>", "", text).strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
        text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                pass
        raise LLMError("BAD_RESPONSE", f"JSON 解析失败: {exc}; 原文前 300 字: {text[:300]}")
