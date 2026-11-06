"""Live 原型：真实数据 + 真实 LLM 的垂直切片。

与 fixture 版共用 `models.py` 的 Evidence / Metric 契约，
因此同一套核验与报告结构可以直接复用。
"""

from .agents import RunResult, compute_metrics, run, validate_live

__all__ = ["run", "RunResult", "compute_metrics", "validate_live"]
