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

    @classmethod
    def from_env(cls) -> "LLMConfig":
        key = os.environ.get("LLM_API_KEY", "").strip()
        if not key:
            raise LLMError("AUTH", "缺少环境变量 LLM_API_KEY（在 .env 或 shell 里设置）")
        return cls(
            base_url=os.environ.get("LLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4").rstrip("/"),
            api_key=key,
            model=os.environ.get("LLM_MODEL", "glm-4-flash"),
            temperature=float(os.environ.get("LLM_TEMPERATURE", "0")),
            timeout=int(os.environ.get("LLM_TIMEOUT", "120")),
        )

    def describe(self) -> dict:
        return {"model": self.model, "base_url": self.base_url, "temperature": self.temperature}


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
    payload: dict = {"model": cfg.model, "messages": messages, "temperature": cfg.temperature}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    if response_format:
        payload["response_format"] = response_format
    headers = {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"}

    last = None
    for attempt in range(max_retries + 1):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=cfg.timeout)
        except requests.RequestException as exc:
            last = LLMError("UPSTREAM", f"{type(exc).__name__}: {exc}")
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code == 200:
            try:
                return r.json()["choices"][0]["message"]
            except (KeyError, IndexError, ValueError) as exc:
                last = LLMError("BAD_RESPONSE", f"响应结构异常: {r.text[:200]}")
                break
        if r.status_code in (429, 500, 502, 503, 504):
            last = LLMError("RATE_LIMIT" if r.status_code == 429 else "UPSTREAM",
                            f"HTTP {r.status_code}: {r.text[:200]}")
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code in (401, 403):
            raise LLMError("AUTH", f"HTTP {r.status_code}: {r.text[:200]}")
        if r.status_code == 404:
            raise LLMError("BAD_MODEL", f"HTTP 404（模型名或路径不对）: {r.text[:200]}")
        raise LLMError("BAD_REQUEST", f"HTTP {r.status_code}: {r.text[:300]}")
    raise last or LLMError("UPSTREAM", "未知错误")


def parse_json_content(content: str) -> dict:
    """模型可能用 ```json 包裹，做一次清洗。"""
    if not content:
        raise LLMError("BAD_RESPONSE", "模型返回空内容")
    text = content.strip()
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
