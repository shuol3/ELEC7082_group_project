from decimal import Decimal, InvalidOperation
from .models import CompanySnapshot, Metric

def dec(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError):
        return None

def ratio(name, numerator, denominator, period, formula, evidence_ids):
    n, d = dec(numerator), dec(denominator)
    if n is None or d is None or d == 0:
        return Metric(name, None, "ratio", period, formula, tuple(evidence_ids), "missing")
    return Metric(name, n / d, "ratio", period, formula, tuple(evidence_ids))

def calculate_metrics(snapshot: CompanySnapshot) -> list[Metric]:
    current, prior = snapshot.periods[0], snapshot.periods[1]
    def eid(field, period):
        prefix = field + "="
        return next(e.evidence_id for e in snapshot.evidence if e.period == period and e.excerpt.startswith(prefix))
    p, q = current["period"], prior["period"]
    return [
        ratio("revenue_growth", dec(current["revenue"]) - dec(prior["revenue"]), prior["revenue"], p,
              "(current revenue - prior revenue) / prior revenue", (eid("revenue", p), eid("revenue", q))),
        ratio("gross_margin", current["gross_profit"], current["revenue"], p,
              "gross profit / revenue", (eid("gross_profit", p), eid("revenue", p))),
        ratio("operating_margin", current["operating_income"], current["revenue"], p,
              "operating income / revenue", (eid("operating_income", p), eid("revenue", p))),
        ratio("free_cash_flow_margin", dec(current["operating_cash_flow"]) - dec(current["capex"]), current["revenue"], p,
              "(operating cash flow - capex) / revenue", (eid("operating_cash_flow", p), eid("capex", p), eid("revenue", p))),
    ]
