import json
from pathlib import Path
from typing import Protocol
from .models import CompanySnapshot, Evidence

class DataSource(Protocol):
    def load(self, ticker: str, as_of: str) -> CompanySnapshot: ...

class FixtureSource:
    def __init__(self, fixture_path: Path):
        self.fixture_path = fixture_path

    def load(self, ticker: str, as_of: str) -> CompanySnapshot:
        data = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        if ticker.upper() != data["ticker"]:
            raise ValueError(f"Fixture source only supports {data['ticker']}")
        if as_of != data["as_of"]:
            raise ValueError(f"Fixture source only supports as_of={data['as_of']}")
        evidence = tuple(Evidence(**item) for item in data["evidence"])
        return CompanySnapshot(
            ticker=data["ticker"], name=data["name"], as_of=data["as_of"],
            source_status=data["source_status"], currency=data["currency"],
            market=data["market"], periods=tuple(data["periods"]), evidence=evidence
        )
