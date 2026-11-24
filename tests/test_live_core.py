"""Offline unit tests for the live layer: no network, only maths and validation."""

import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from company_research.live.agents import compute_metrics, validate_live
from company_research.live.sources import PriceResult, SecResult
from company_research.models import Evidence


def _ev(eid, value, period="FY2026", unit="USD"):
    return Evidence(eid, "test", "test://", "2026-11-03", "2026-11-05", period, "USD", unit, f"{eid}={value}", value)


def fake_sec():
    fields = {"revenue": 478834e6, "gross_profit": 233602e6, "operating_income": 158063e6,
              "net_income": 132182e6, "operating_cash_flow": 145097e6, "capex": 9041e6}
    # prior year needs every line item too, or yoy and bps cannot be computed
    prev = {"revenue": 416161e6, "gross_profit": 195200e6, "operating_income": 133050e6,
            "net_income": 112010e6, "operating_cash_flow": 111480e6, "capex": 12710e6}
    cur = {"period": "FY2026", "period_end": "2026-09-26", "filed": "2026-11-03", **fields}
    old = {"period": "FY2025", "period_end": "2025-09-27", "filed": "2025-10-31", **prev}
    for slot in (cur, old):
        for k in ("revenue", "gross_profit", "operating_income", "net_income",
                  "operating_cash_flow", "capex"):
            if k in slot:
                eid = f"AAPL-SEC-{slot['period']}-{k.upper()}"
                slot[f"{k}__eid"] = eid
    ev = [_ev(f"AAPL-SEC-FY2026-{k.upper()}", v) for k, v in fields.items()]
    ev += [_ev(f"AAPL-SEC-FY2025-{k.upper()}", v, "FY2025") for k, v in prev.items()]
    ev += [_ev("AAPL-SEC-SHARES", 14.53e9, "2026-10-30")]
    return SecResult(cik="0000320193", name="Apple Inc.", periods=[cur, old], evidence=ev,
                     shares_outstanding=14.53e9, shares_evidence_id="AAPL-SEC-SHARES")


def fake_price():
    ev = [_ev("AAPL-YF-20261105-CLOSE", 344.17, "2026-11-05", "per share")]
    return PriceResult(price=344.17, currency="USD", as_of_used="2026-11-05",
                       high_52w=349.51, low_52w=246.63, volume=75457100,
                       avg_volume_30d=44070040, change_30d=0.025, evidence=ev)


def test_metrics_match_evidence():
    sec, price = fake_sec(), fake_price()
    m = {x.name: x for x in compute_metrics(sec, price)}
    assert round(float(m["revenue_growth"].value) * 100, 1) == 15.1
    assert round(float(m["gross_margin"].value) * 100, 1) == 48.8
    assert round(float(m["pe_fy"].value), 2) == 37.83   # fiscal-year multiple, not TTM


def test_unknown_citation_is_blocked():
    sec, price = fake_sec(), fake_price()
    metrics = compute_metrics(sec, price)
    text = "not investment advice [AAPL-SEC-FY2026-REV] [FAKE-ID]"
    v = validate_live(sec, price, metrics, {"summary": "x"}, text)
    assert v["ok"] is False
    assert any("FAKE-ID" in e for e in v["errors"])


def test_tampered_metric_is_blocked():
    sec, price = fake_sec(), fake_price()
    metrics = compute_metrics(sec, price)
    metrics[0] = type(metrics[0])("revenue_growth", Decimal("0.5"), "ratio", "FY2026",
                                  metrics[0].formula, metrics[0].evidence_ids)
    v = validate_live(sec, price, metrics, {"summary": "x"}, "not investment advice")
    assert any("V3" in e for e in v["errors"])


def test_fabricated_price_target_is_blocked():
    """What models do most often: invent a price target. V6 must block it."""
    sec, price = fake_sec(), fake_price()
    metrics = compute_metrics(sec, price)
    v = validate_live(sec, price, metrics, {"summary": "x"},
                      "not investment advice. The stock could reach $400 within a year.")
    assert v["ok"] is False
    assert any("V6" in e and "400" in e for e in v["errors"])


def test_real_figures_pass():
    sec, price = fake_sec(), fake_price()
    metrics = compute_metrics(sec, price)
    text = ("not investment advice. Revenue of $478.83 billion grew 15.1%, gross margin 48.8%, "
            "close $344.17 [AAPL-YF-20261105-CLOSE].")
    v = validate_live(sec, price, metrics, {"summary": "x"}, text)
    assert v["ok"] is True, v["errors"]


def test_derived_figures_are_allowed():
    """Derived figures the model computes itself must pass - they are the substance of the note."""
    sec, price = fake_sec(), fake_price()
    metrics = compute_metrics(sec, price)
    text = ("not investment advice. Revenue rose by $62.7 billion year over year "
            "[AAPL-SEC-FY2026-REVENUE]. Operating income grew 18.8% "
            "[AAPL-SEC-FY2026-OPERATING_INCOME].")
    v = validate_live(sec, price, metrics, {"summary": "x"}, text)
    assert v["ok"] is True, v["errors"]


def test_wrong_bps_is_blocked():
    """bps must be recomputable: gross margin moved ~189 bps, so 500 is fabricated."""
    sec, price = fake_sec(), fake_price()
    metrics = compute_metrics(sec, price)
    text = ("not investment advice. Gross margin expanded 500 bps "
            "[AAPL-SEC-FY2026-GROSS_PROFIT].")
    v = validate_live(sec, price, metrics, {"summary": "x"}, text)
    assert v["ok"] is False
    assert any("bps" in e.lower() or "basis" in e.lower() for e in v["errors"])
