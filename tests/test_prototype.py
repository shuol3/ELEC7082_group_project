import json
from pathlib import Path
from uuid import uuid4
from company_research.pipeline import run
from company_research.sources import FixtureSource
from company_research.analysis import DeterministicAnalyzer
from company_research.validation import validate

ROOT = Path(__file__).parents[1]
FIXTURE = ROOT / "company_research" / "fixtures" / "sample_company.json"

def test_end_to_end():
    output_dir = ROOT / "outputs" / f"test_{uuid4().hex}"
    md, js = run("DEMO", "2024-12-31", output_dir, FIXTURE)
    assert "Illustrative offline sample data" in md.read_text(encoding="utf-8")
    payload = json.loads(js.read_text(encoding="utf-8"))
    assert payload["valid"] is True
    assert any(x["name"] == "revenue_growth" for x in payload["metrics"])

def test_metrics_are_deterministic():
    snapshot = FixtureSource(FIXTURE).load("DEMO", "2024-12-31")
    analysis = DeterministicAnalyzer().analyze(snapshot)
    growth = next(m for m in analysis.metrics if m.name == "revenue_growth")
    assert round(float(growth.value), 4) == 0.2

def test_invalid_citation_fails():
    snapshot = FixtureSource(FIXTURE).load("DEMO", "2024-12-31")
    analysis = DeterministicAnalyzer().analyze(snapshot)
    result = validate(snapshot, analysis, "> Illustrative offline sample data [E999]")
    assert not result.ok
