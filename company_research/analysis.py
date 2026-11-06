from .models import Analysis, CompanySnapshot
from .metrics import calculate_metrics

class DeterministicAnalyzer:
    def analyze(self, snapshot: CompanySnapshot) -> Analysis:
        metrics = calculate_metrics(snapshot)
        by_name = {m.name: m for m in metrics}
        cite = lambda metric: list(metric.evidence_ids)
        facts = [
            {"text": f"Market price is {snapshot.market['price']} {snapshot.currency} as of {snapshot.as_of}.", "evidence_ids": ["E001"]},
            {"text": f"Reported revenue for {snapshot.periods[0]['period']} is {snapshot.periods[0]['revenue']} million {snapshot.currency}.", "evidence_ids": cite(by_name["revenue_growth"])[0:1]},
        ]
        inferences = [{"text": "The fixture indicates improving scale if revenue growth remains positive.", "evidence_ids": cite(by_name["revenue_growth"]), "type": "inference"}]
        assumptions = [{"text": "Scenario labels are illustrative and are not forecasts or investment advice.", "evidence_ids": []}]
        limitations = [
            "The run uses illustrative offline fixture data, not live market or filing data.",
            "No valuation multiple is calculated because the fixture has no share count or EPS.",
        ]
        return Analysis(snapshot.ticker, facts, inferences, assumptions, limitations, metrics)
