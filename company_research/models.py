from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    source: str
    uri: str
    published_at: str
    retrieved_at: str
    period: str
    currency: str
    unit: str
    excerpt: str
    value: Any

@dataclass(frozen=True)
class Metric:
    name: str
    value: Decimal | None
    unit: str
    period: str
    formula: str
    evidence_ids: tuple[str, ...]
    status: str = "available"

@dataclass(frozen=True)
class CompanySnapshot:
    ticker: str
    name: str
    as_of: str
    source_status: str
    currency: str
    market: dict[str, Any]
    periods: tuple[dict[str, Any], ...]
    evidence: tuple[Evidence, ...]

@dataclass
class Analysis:
    ticker: str
    facts: list[dict[str, Any]] = field(default_factory=list)
    inferences: list[dict[str, Any]] = field(default_factory=list)
    assumptions: list[dict[str, Any]] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    metrics: list[Metric] = field(default_factory=list)

@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
