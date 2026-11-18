"""公共数据契约。整个项目只有两个类型需要所有人对齐。

`Evidence` —— 一条可追溯的事实：数值 + 来源 + 期间 + 披露日 + 原文片段。
`Metric`   —— 由 Evidence 算出来的指标：值 + 公式 + 它引用了哪几条证据。

模型只能引用 Evidence 的 ID，不能凭空产生数值；指标一律由代码计算，
因此"报告里的每个数字都能回溯、都能重算"这两件事在类型层面就成立了。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class Evidence:
    evidence_id: str      # 语义化 ID，如 NVDA-SEC-FY2026-REV
    source: str           # 人可读的来源，如 "SEC EDGAR 10-K"
    uri: str              # 可点开的原始位置（SEC accession / Yahoo 行情 URL）
    published_at: str     # 披露日
    retrieved_at: str     # 抓取时刻
    period: str           # 所属期间，如 FY2026
    currency: str         # USD / CNY / TWD …
    unit: str             # USD / per share / shares
    excerpt: str          # 支撑该数值的原文片段（报告证据表直接展示）
    value: Any            # 原始数值


@dataclass(frozen=True)
class Metric:
    name: str
    value: Decimal | None            # None 表示算不出来，报告里写 data unavailable
    unit: str                        # ratio / USD
    period: str
    formula: str                     # 展示给读者，核验时也用它重算
    evidence_ids: tuple[str, ...]
    status: str = "available"        # available / missing
