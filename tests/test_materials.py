"""Offline tests for the materials contract: facts, claims, forward scenarios, serialisation.

No network: everything is built from small synthetic inputs so the tests describe the contract
rather than whatever the market did today.
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parents[1]))

from company_research.live import materials, quarters as quarters_mod
from tests.test_live_core import fake_price, fake_sec


def fake_quarters(ttm_net_income: float | None = 120e9):
    q1 = quarters_mod.Quarter(label="FY2027Q1", period_end="2026-04-26",
                              period_type="single_quarter",
                              values={"revenue": 81.61e9, "net_income": 58.32e9},
                              evidence_ids={"revenue": ["NVDA-SEC-FY2027Q1-REV"],
                                            "net_income": ["NVDA-SEC-FY2027Q1-NI"]})
    q4 = quarters_mod.Quarter(label="FY2026Q4", period_end="2026-01-25",
                              period_type="derived_q4",
                              values={"revenue": 68.13e9, "net_income": 42.96e9},
                              evidence_ids={"revenue": ["NVDA-SEC-FY2026-REV", "NVDA-SEC-FY2026Q4-9M-REV"],
                                            "net_income": []})
    ttm = {"revenue": 302.97e9, "net_income": ttm_net_income} if ttm_net_income else {}
    return quarters_mod.QuarterlyResult(single=[q1, q4], ytd=[], ttm=ttm,
                                        evidence=[], missing=[] if ttm else ["ttm"])


def test_pe_ttm_only_when_four_quarters_exist():
    from company_research.live.agents import compute_metrics
    sec, price = fake_sec(), fake_price()
    without = {m.name for m in compute_metrics(sec, price)}
    assert "pe_fy" in without
    assert "pe_ttm" not in without          # a fiscal-year multiple must not be called TTM

    with_ttm = {m.name for m in compute_metrics(sec, price, quarters=fake_quarters())}
    assert "pe_ttm" in with_ttm


def test_ttm_pe_differs_from_fiscal_year_pe():
    from company_research.live.agents import compute_metrics
    sec, price = fake_sec(), fake_price()
    metrics = {m.name: m for m in compute_metrics(sec, price, quarters=fake_quarters())}
    assert float(metrics["pe_ttm"].value) != float(metrics["pe_fy"].value)


def test_facts_are_typed_and_cited():
    sec, price = fake_sec(), fake_price()
    from company_research.live.agents import compute_metrics
    metrics = compute_metrics(sec, price, quarters=fake_quarters())
    facts = materials.build_facts("NVDA", sec, price, metrics, fake_quarters(), None)

    kinds = {f["kind"] for f in facts}
    assert kinds <= {"reported", "derived", "guidance", "assumption", "scenario_output"}
    assert len({f["id"] for f in facts}) == len(facts)          # unique ids
    for f in facts:
        assert set(materials.FACT_FIELDS) == set(f)             # schema is consistent
        if f["kind"] == "derived":
            assert f["formula"], f"{f['id']} is derived but carries no formula"


def test_claims_drop_unknown_evidence_and_flag_review():
    analysis = {"claims": [
        {"text": "Revenue grew 15.1%.", "type": "fact", "evidence": ["AAPL-SEC-FY2026-REV"], "confidence": "high"},
        {"text": "Something unsupported.", "type": "fact", "evidence": ["MADE-UP-ID"], "confidence": "low"},
    ]}
    claims = materials.build_claims("AAPL", analysis, {"AAPL-SEC-FY2026-REV"})
    assert len(claims) == 2
    assert claims[0]["evidence_ids"] == ["AAPL-SEC-FY2026-REV"]
    assert claims[1]["evidence_ids"] == []
    assert claims[1]["needs_human_review"] is True
    assert set(claims[0]) == set(materials.CLAIM_FIELDS)


def test_forward_scenarios_are_computed_by_code_and_have_no_price_target():
    sec, price = fake_sec(), fake_price()
    analysis = {"scenarios": {"bear": {"revenue_growth": -0.10, "operating_margin": 0.30},
                              "base": {"revenue_growth": 0.05, "operating_margin": 0.40},
                              "bull": {"revenue_growth": 0.20, "operating_margin": 0.50}}}
    forward = materials.build_forward("AAPL", sec, fake_quarters(ttm_net_income=None), analysis)

    revenue = float(sec.periods[0]["revenue"])
    for case, growth in (("bear", -0.10), ("base", 0.05), ("bull", 0.20)):
        got = forward["scenarios"][case]["revenue_next_fy"]
        assert abs(got - revenue * (1 + growth)) < 1, case
        assert forward["scenarios"][case]["assumption_ids"] == [f"AAPL-A-{case}"]

    # no price level anywhere: the scenarios carry operating numbers only
    for case, payload in forward["scenarios"].items():
        assert not any("price" in k or "target" in k for k in payload), case
    assert "guidance" in forward and forward["guidance"] == []
    assert all(a["basis"].startswith("analyst assumption") for a in forward["assumptions"])


def test_jsonl_round_trip_and_no_nan():
    rows = [{"id": "A", "value": 1.0}, {"id": "B", "value": float("inf")}, {"id": "C", "value": 2.5}]
    import tempfile
    path = Path(tempfile.mkdtemp()) / "x.jsonl"
    materials.write_jsonl(path, rows)
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 3
    parsed = [json.loads(l) for l in lines]
    assert parsed[1]["value"] is None          # Infinity is not valid JSON
    assert [p["id"] for p in parsed] == ["A", "B", "C"]   # order is stable


def test_quarter_buckets():
    assert quarters_mod._bucket(90) == "single"
    assert quarters_mod._bucket(181) == "h1"
    assert quarters_mod._bucket(273) == "nine_month"
    assert quarters_mod._bucket(365) == "fy"
    assert quarters_mod._bucket(30) == "other"


def test_quarter_serialisation_is_stable():
    q = fake_quarters().single[0]
    d = q.as_dict()
    assert d["period_type"] == "single_quarter"
    assert d["evidence_ids"]["revenue"] == ["NVDA-SEC-FY2027Q1-REV"]
    assert json.loads(json.dumps(d))["label"] == "FY2027Q1"
