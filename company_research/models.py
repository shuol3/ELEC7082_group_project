"""Shared data contract. Two types is all anyone has to agree on.

`Evidence` - one traceable fact: value + source + period + filing date + excerpt.
`Metric`   - a figure computed from Evidence: value + formula + which evidence it cites.

The model may cite an Evidence id but may not invent a value; metrics are always computed
by code, so 'every number is traceable and recomputable' holds at the type level.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class Evidence:
    evidence_id: str      # semantic id, e.g. NVDA-SEC-FY2026-REV
    source: str           # human-readable source, e.g. "SEC EDGAR 10-K"
    uri: str              # clickable origin (SEC accession / Yahoo quote URL)
    published_at: str     # filing or publication date
    retrieved_at: str     # retrieval timestamp
    period: str           # fiscal period, e.g. FY2026
    currency: str         # USD / CNY / TWD …
    unit: str             # USD / per share / shares
    excerpt: str          # the source snippet backing this value (shown in the evidence table)
    value: Any            # raw value


@dataclass(frozen=True)
class Metric:
    name: str
    value: Decimal | None            # None means it cannot be computed; the report says data unavailable
    unit: str                        # ratio / USD
    period: str
    formula: str                     # shown to the reader and used to recompute during validation
    evidence_ids: tuple[str, ...]
    status: str = "available"        # available / missing
