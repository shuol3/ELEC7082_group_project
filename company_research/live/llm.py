"""LLM client: requests only, speaking the OpenAI-compatible /chat/completions.

Switching provider is an environment change, not a code change:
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
    retries: int = 2
    thinking: str = ""                   # "disabled" turns off reasoning on models that support it
    fallbacks: tuple[str, ...] = ()
    served_model: str | None = None      # the model that actually answered (may be a fallback)

    @classmethod
    def from_env(cls) -> "LLMConfig":
        key = os.environ.get("LLM_API_KEY", "").strip()
        if not key:
            raise LLMError("AUTH", "LLM_API_KEY is not set (put it in .env or export it)")
        fb = os.environ.get("LLM_FALLBACK_MODELS", "glm-4-flash-250414,glm-z1-flash")
        return cls(
            base_url=os.environ.get("LLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4").rstrip("/"),
            api_key=key,
            model=os.environ.get("LLM_MODEL", "glm-4.7-flash"),
            temperature=float(os.environ.get("LLM_TEMPERATURE", "0")),
            timeout=int(os.environ.get("LLM_TIMEOUT", "120")),
            max_tokens=int(os.environ.get("LLM_MAX_TOKENS", "16384")),
            retries=int(os.environ.get("LLM_RETRIES", "2")),
            thinking=os.environ.get("LLM_THINKING", "").strip().lower(),
            fallbacks=tuple(m.strip() for m in fb.split(",") if m.strip()),
        )

    @property
    def chain(self) -> tuple[str, ...]:
        """Primary model plus fallbacks, deduplicated and order-preserving."""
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
    """Minimal .env reader, so python-dotenv stays out of the dependency list."""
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
    if cfg.thinking == "disabled":
        # Reasoning models spend the whole budget thinking before writing any content.
        # Zhipu accepts this switch; on providers that ignore it the request still works.
        payload["thinking"] = {"type": "disabled"}
    headers = {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"}

    # Primary + fallback chain; only fail when the whole chain fails. Free tiers rate limit hard.
    last = None
    for model in cfg.chain:
        payload["model"] = model
        for attempt in range(max(cfg.retries, max_retries) + 1):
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
                    last = LLMError("BAD_RESPONSE", f"unexpected response shape: {r.text[:200]}")
                    break
                # Reasoning models spend the budget on thinking: they come back with
                # finish_reason=length, or with an empty content and only reasoning_content.
                # A tool-call reply is legitimately empty, so that case is excluded.
                content = (msg.get("content") or "").strip()
                has_tools = bool(msg.get("tool_calls"))
                starved = choice.get("finish_reason") == "length" or (not content and not has_tools)
                if starved and payload["max_tokens"] < 32768:
                    payload["max_tokens"] = min(payload["max_tokens"] * 2, 32768)
                    last = LLMError("TRUNCATED",
                                    f"{model}: output truncated or empty, raised max_tokens to {payload['max_tokens']}")
                    continue
                if not content and not has_tools:
                    last = LLMError("BAD_RESPONSE",
                                    f"{model} returned empty content even at max_tokens={payload['max_tokens']}")
                    break
                cfg.served_model = model
                return msg
            if r.status_code in (429, 500, 502, 503, 504):
                rate_limited = r.status_code == 429
                last = LLMError("RATE_LIMIT" if rate_limited else "UPSTREAM",
                                f"{model}: HTTP {r.status_code}: {r.text[:160]}")
                # A free-tier 429 often clears within seconds; too short a backoff silently downgrades the run
                time.sleep(6.0 * (attempt + 1) if rate_limited else 1.5 * (attempt + 1))
                continue
            if r.status_code in (401, 403):
                raise LLMError("AUTH", f"HTTP {r.status_code}: {r.text[:200]}")
            if r.status_code == 404:
                raise LLMError("BAD_MODEL", f"HTTP 404 (wrong model name or path): {model}: {r.text[:160]}")
            raise LLMError("BAD_REQUEST", f"HTTP {r.status_code}: {r.text[:300]}")
        # retries exhausted for this model -> move to the next one
    raise last or LLMError("UPSTREAM", "every model in the chain failed")


def parse_json_content(content: str) -> dict:
    """Clean the model output, then parse JSON.

    Two cases actually observed:
    - glm-z1-flash puts its reasoning in <think>...</think> inside content; strip it first.
    - some models still wrap the JSON in a ```json fence.
    """
    if not content:
        raise LLMError("BAD_RESPONSE", "the model returned empty content")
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
        raise LLMError("BAD_RESPONSE", f"JSON parse failed: {exc}; first 300 chars: {text[:300]}")
