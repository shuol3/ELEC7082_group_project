"""Quarterly facts from the XBRL companyfacts endpoint.

Annual and quarterly numbers must never share one series: the metric code assumes
periods[0] and periods[1] are consecutive fiscal years. So this module returns three
clearly separate lists - single quarters, year-to-date spans, and a TTM aggregate - and
nothing downstream merges them.

Q4 is never filed as a 10-Q. When both the full year and the nine-month YTD are available
it is derived as FY - 9M, marked `derived_q4`, and carries the evidence ids of both inputs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

from . import sources
from ..models import Evidence

FIELDS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
}

SHORT = {"revenue": "REV", "gross_profit": "GP", "operating_income": "OPINC",
         "net_income": "NI", "operating_cash_flow": "OCF", "capex": "CAPEX"}


@dataclass
class Quarter:
    label: str
    period_end: str
    period_type: str                  # single_quarter | derived_q4
    values: dict[str, float] = field(default_factory=dict)
    evidence_ids: dict[str, list[str]] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"label": self.label, "period_end": self.period_end,
                "period_type": self.period_type,
                "values": {k: round(v, 2) for k, v in self.values.items()},
                "evidence_ids": self.evidence_ids}


@dataclass
class QuarterlyResult:
    single: list[Quarter] = field(default_factory=list)   # newest first
    ytd: list[dict] = field(default_factory=list)
    ttm: dict[str, float] = field(default_factory=dict)
    evidence: list[Evidence] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def _days(p: dict) -> int | None:
    if not p.get("start") or not p.get("end"):
        return None
    return (date.fromisoformat(p["end"]) - date.fromisoformat(p["start"])).days


def _bucket(days: int) -> str:
    if 60 <= days <= 100:
        return "single"
    if 150 <= days <= 210:
        return "h1"
    if 240 <= days <= 290:
        return "nine_month"
    if 330 <= days <= 380:
        return "fy"
    return "other"


def _collect_points(facts: dict, as_of: str) -> dict[str, list[dict]]:
    per_field: dict[str, list[dict]] = {}
    for name, tags in FIELDS.items():
        best = None
        for tag in tags:
            if tag not in facts:
                continue
            pts = []
            for unit, items in facts[tag]["units"].items():
                if not (len(unit) == 3 and unit.isalpha()):
                    continue
                for p in items:
                    if p.get("filed", "9999") > as_of or "start" not in p:
                        continue
                    d = _days(p)
                    if d is None:
                        continue
                    pts.append({"start": p["start"], "end": p["end"], "val": p["val"],
                                "dur": d, "bucket": _bucket(d), "form": p.get("form", ""),
                                "fp": p.get("fp", ""), "fy": p.get("fy"),
                                "accn": p.get("accn", ""), "filed": p.get("filed", ""),
                                "unit": unit, "tag": tag})
            if pts and (best is None or pts[-1]["end"] > best[-1]["end"]):
                best = pts
        if best:
            per_field[name] = best
    return per_field


def fetch_quarterly(ticker: str, as_of: str, limit: int = 4) -> QuarterlyResult:
    cik, _ = sources.resolve_cik(ticker)
    raw = sources._cached_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                              {"User-Agent": sources.SEC_UA})
    facts = json.loads(raw).get("facts", {}).get("us-gaap", {})
    per_field = _collect_points(facts, as_of)
    result = QuarterlyResult()
    if not per_field:
        result.missing.append("quarterly facts")
        return result

    # end date -> span bucket -> field -> point
    # Keeping the bucket is essential: the same end date carries both a single quarter and
    # a nine-month YTD fact, and collapsing to the shortest span destroys the YTD series.
    by_end: dict[str, dict[str, dict[str, dict]]] = {}
    for name, pts in per_field.items():
        for p in pts:
            if p["bucket"] == "other":
                continue
            by_end.setdefault(p["end"], {}).setdefault(p["bucket"], {}).setdefault(name, p)

    retrieved = sources._now()
    evidence: list[Evidence] = []
    seen_ids: set[str] = set()

    def make_evidence(label: str, field_name: str, p: dict, note: str = "") -> str:
        eid = f"{ticker.upper()}-SEC-{label}-{SHORT[field_name]}"
        if eid in seen_ids:
            return eid
        seen_ids.add(eid)
        evidence.append(Evidence(
            evidence_id=eid,
            source=f"SEC EDGAR {p['form'] or '10-Q'} {label}{(' ' + note) if note else ''}",
            uri=f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
            published_at=p["filed"], retrieved_at=retrieved,
            period=f"{p['start']}..{p['end']}", currency=p["unit"], unit=p["unit"],
            excerpt=f"{field_name}={p['val']} (tag {p['tag']}, {p['form']} filed {p['filed']})",
            value=p["val"],
        ))
        return eid

    quarters: list[Quarter] = []
    for end, buckets in sorted(by_end.items(), reverse=True):
        singles = buckets.get("single", {})
        if not singles:
            continue
        fy = next((v["fy"] for v in singles.values() if v.get("fy")), None)
        fp = next((v["fp"] for v in singles.values() if v.get("fp")), "")
        label = f"FY{fy}{fp}" if fy and fp else f"Q@{end}"
        q = Quarter(label=label, period_end=end, period_type="single_quarter")
        for name, p in singles.items():
            q.values[name] = p["val"]
            q.evidence_ids[name] = [make_evidence(label, name, p)]
        quarters.append(q)

    # derive Q4 = FY - nine-month YTD (same fiscal-year start, different end)
    for fy_end, buckets in sorted(by_end.items(), reverse=True):
        fy_slot = buckets.get("fy", {})
        if not fy_slot:
            continue
        fy_start = next(iter(fy_slot.values()))["start"]
        nine = None
        for end, b in by_end.items():
            cand = b.get("nine_month", {})
            if cand and next(iter(cand.values()))["start"] == fy_start:
                nine = cand
                break
        if not nine:
            continue
        fy_label = next((f"FY{v['fy']}" for v in fy_slot.values() if v.get("fy")),
                        f"FY{fy_end[:4]}")
        q4 = Quarter(label=f"{fy_label}Q4", period_end=fy_end, period_type="derived_q4")
        for name, p in fy_slot.items():
            if name not in nine:
                continue
            val = p["val"] - nine[name]["val"]
            if val <= 0:
                continue
            q4.values[name] = val
            q4.evidence_ids[name] = [make_evidence(fy_label, name, p, "FY"),
                                     make_evidence(f"{fy_label}9M", name, nine[name], "9M")]
        if q4.values:
            quarters.append(q4)

    quarters.sort(key=lambda q: q.period_end, reverse=True)
    result.single = quarters[:limit + 2]
    # keep only the evidence the surviving quarters actually reference
    used = {eid for q in result.single for eids in q.evidence_ids.values() for eid in eids}
    result.evidence = [e for e in evidence if e.evidence_id in used]

    # year-to-date spans stay separate, never merged into the quarterly series
    for end, buckets in sorted(by_end.items(), reverse=True):
        for span, tag in (("H1", "h1"), ("9M", "nine_month")):
            vals = {k: v["val"] for k, v in buckets.get(tag, {}).items()}
            if vals:
                result.ytd.append({"period_end": end, "span": span,
                                   "values": {k: round(v, 2) for k, v in vals.items()}})
                break

    # TTM: four consecutive single quarters, oldest and newest 320-400 days apart
    # derived Q4 counts as a quarter: skipping it would sum four non-contiguous quarters
    clean = result.single[:4]
    if len(clean) == 4:
        span = (date.fromisoformat(clean[0].period_end)
                - date.fromisoformat(clean[3].period_end)).days
        fields = set(clean[0].values) & set(clean[1].values) & set(clean[2].values) & set(clean[3].values)
        # four consecutive quarters: newest end minus oldest end is ~273 days, not a year
        if 250 <= span <= 300 and fields:
            result.ttm = {k: sum(q.values[k] for q in clean) for k in fields}
        else:
            result.missing.append("ttm (quarters are not contiguous)")
    if not result.ttm:
        result.missing.append("ttm")

    return result


def quarterly_evidence_ids(result: QuarterlyResult, field_name: str | None = None) -> list[str]:
    ids = []
    for q in result.single:
        for name, eids in q.evidence_ids.items():
            if field_name and name != field_name:
                continue
            ids.extend(eids)
    return ids
