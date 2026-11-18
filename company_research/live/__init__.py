"""Live path: a vertical slice of real data plus a real LLM.

Shares the Evidence / Metric contract from `models.py`,
so validation and the report structure are reused as-is.
"""

from .agents import RunResult, compute_metrics, run, validate_live

__all__ = ["run", "RunResult", "compute_metrics", "validate_live"]
