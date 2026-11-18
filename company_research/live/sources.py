"""Data layer: the only module allowed to touch the network.

Design constraints:
1. Return Evidence, never bare numbers - each figure carries its URI, period and filing date.
2. Point-in-time correctness: only facts with `filed <= as_of` are used,
   so re-running the same as_of must reproduce the same output.
3. Failures are returned as typed errors, not raised at the caller.
"""

from __future__ import annotations

import json
import time
import urllib.parse
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

import requests

from ..models import Evidence

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "cache"

SEC_UA = "ELEC7082 group project research prototype (contact: student@hku.hk)"
YF_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


class SourceError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _cached_get(url: str, headers: dict, ttl_s: int = 86400, timeout: int = 30) -> bytes:
    """GET with an on-disk cache: makes a demo reproducible offline and spares the SEC API."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = urllib.parse.quote(url, safe="")[:180]
    path = CACHE / f"{key}.bin"
    if path.exists() and (time.time() - path.stat().st_mtime) < ttl_s:
        return path.read_bytes()
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        if path.exists():  # network down but cache present -> degrade silently
            return path.read_bytes()
        raise SourceError("UPSTREAM", f"{url} -> {type(exc).__name__}") from exc
    if resp.status_code != 200:
        raise SourceError("UPSTREAM", f"{url} -> HTTP {resp.status_code}")
    path.write_bytes(resp.content)
    return resp.content


# --------------------------------------------------------------------------- SEC

# candidate XBRL tags per line item (filers differ; the freshest match wins)
TAGS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
}

FIELD_LABEL = {
    "revenue": "REV",
    "gross_profit": "GP",
    "operating_income": "OPINC",
    "net_income": "NI",
    "operating_cash_flow": "OCF",
    "capex": "CAPEX",
}


@dataclass
class Filing:
    accession: str
    form: str
    filed: str

    @property
    def url(self) -> str:
        acc = self.accession.replace("-", "")
        return f"https://www.sec.gov/Archives/edgar/data/{self.accession.split('-')[0]}/{acc}/"


@dataclass
class SecResult:
    cik: str
    name: str
    periods: list[dict] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    shares_outstanding: float | None = None
    shares_evidence_id: str | None = None
    latest_10k: Filing | None = None
    form: str = "10-K"
    currency: str = "USD"


def resolve_cik(ticker: str) -> tuple[str, str]:
    raw = _cached_get("https://www.sec.gov/files/company_tickers.json", {"User-Agent": SEC_UA}, ttl_s=7 * 86400)
    table = json.loads(raw)
    for row in table.values():
        if row["ticker"].upper() == ticker.upper():
            return f"{row['cik_str']:010d}", row["title"]
    raise SourceError("NO_DATA", f"ticker {ticker} not found in SEC company_tickers.json")


def _annual_points(concept: dict, as_of: str) -> list[dict]:
    """Annual facts (10-K or 20-F), deduplicated by period end (earliest filing kept).

    Currency is not hardcoded to USD: TSM reports in TWD, so any 3-letter unit is accepted.
    """
    pts = []
    for unit, items in concept.get("units", {}).items():
        if not (len(unit) == 3 and unit.isalpha()):
            continue
        for p in items:
            if p.get("form") not in ("10-K", "20-F") or p.get("fp") != "FY":
                continue
            if not p.get("start") or not p.get("end") or p.get("filed", "9999") > as_of:
                continue
            # keep only near-full-year periods (drops quarterly items tagged FY)
            days = (date.fromisoformat(p["end"]) - date.fromisoformat(p["start"])).days
            if days < 330:
                continue
            pts.append({"end": p["end"], "val": p["val"], "accn": p.get("accn", ""),
                        "filed": p.get("filed", ""), "form": p.get("form", "10-K"),
                        "fy": p.get("fy"), "fp": p.get("fp"), "unit": unit})
    # one row per period end (later 10-Ks may restate)
    seen, out = set(), []
    for p in sorted(pts, key=lambda x: (x["end"], x["filed"])):
        if p["end"] in seen:
            continue
        seen.add(p["end"])
        out.append(p)
    return out


def fetch_fundamentals(ticker: str, as_of: str, years: int = 3) -> SecResult:
    cik, name = resolve_cik(ticker)
    raw = _cached_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", {"User-Agent": SEC_UA})
    facts = json.loads(raw)
    gaap = facts.get("facts", {}).get("us-gaap", {})

    # 1) collect the six line items per fiscal year
    #    A line item can have several candidate tags with different coverage (NVDA's old
    #    capex tag stops at 2012). Pick by newest coverage, never by list order.
    by_end: dict[str, dict] = {}
    for fname, candidates in TAGS.items():
        best = None  # (tag, pts)
        for tag in candidates:
            if tag not in gaap:
                continue
            pts = _annual_points(gaap[tag], as_of)
            if not pts:
                continue
            if best is None or pts[-1]["end"] > best[1][-1]["end"]:
                best = (tag, pts)
        if best is None:
            continue
        tag, pts = best
        for p in pts:
            slot = by_end.setdefault(p["end"], {"period_end": p["end"], "filed": p["filed"]})
            if fname not in slot:
                slot[fname] = p["val"]
                slot[f"{fname}__tag"] = tag
                slot[f"{fname}__accn"] = p["accn"]
                slot["form"] = p.get("form", "10-K")
                slot.setdefault("currency", p.get("unit", "USD"))
                slot["filed"] = max(slot["filed"], p["filed"])
    periods = [s for s in by_end.values() if s.get("revenue") is not None]
    periods.sort(key=lambda x: x["period_end"], reverse=True)
    periods = periods[:years]
    if len(periods) < 2:
        raise SourceError("NO_DATA", f"{ticker}: found only {len(periods)} full year(s) with revenue; cannot compute growth")

    # Guard: if the newest year is more than 18 months older than as_of, either the tag
    # is stale or the filer stopped. Never present an old year as current (NVDA did exactly that).
    latest_end = date.fromisoformat(periods[0]["period_end"])
    try:
        as_of_d = date.fromisoformat(as_of)
    except ValueError:
        as_of_d = latest_end
    if (as_of_d - latest_end).days > 550:
        raise SourceError(
            "STALE",
            f"{ticker}: newest year ends {periods[0]['period_end']}, {(as_of_d - latest_end).days} days before as_of={as_of}. "
            f"The filer may have stopped tagging this item, or reports only in 10-Q.")

    # 2) build Evidence records
    ev: list[Evidence] = []
    retrieved = _now()
    for slot in periods:
        fy = f"FY{slot['period_end'][:4]}"
        slot["period"] = fy
        for fname in TAGS:
            if fname not in slot:
                continue
            accn = slot[f"{fname}__accn"]
            form = slot.get("form", "10-K")
            eid = f"{ticker.upper()}-SEC-{fy}-{FIELD_LABEL[fname]}"
            slot[f"{fname}__eid"] = eid
            ev.append(Evidence(
                evidence_id=eid, source=f"SEC EDGAR {form}", uri=Filing(accn, form, slot["filed"]).url,
                published_at=slot["filed"], retrieved_at=retrieved, period=fy,
                currency=slot.get("currency", "USD"), unit=slot.get("currency", "USD"),
                excerpt=f"{fname}={slot[fname]} (tag {slot[f'{fname}__tag']}, {form} filed {slot['filed']})",
                value=slot[fname],
            ))

    # 3) shares outstanding -> market cap and P/E
    shares, shares_eid = None, None
    dei = facts.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {})
    best = None
    for unit, items in dei.get("units", {}).items():
        for p in items:
            if p.get("filed", "9999") > as_of or not p.get("val"):
                continue
            if best is None or p["filed"] > best["filed"]:
                best = p
    if best:
        shares = float(best["val"])
        shares_eid = f"{ticker.upper()}-SEC-SHARES"
        ev.append(Evidence(
            evidence_id=shares_eid, source="SEC EDGAR dei", uri=f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
            published_at=best["filed"], retrieved_at=retrieved,
            period=f"as_of_{best['filed']}", currency="USD", unit="shares",
            excerpt=f"EntityCommonStockSharesOutstanding={best['val']} (filed {best['filed']})", value=shares,
        ))

    latest_10k = None
    form = periods[0].get("form", "10-K")
    currency = periods[0].get("currency", "USD")
    for slot in periods:
        for fname in TAGS:
            if fname in slot:
                latest_10k = Filing(slot[f"{fname}__accn"], slot.get("form", "10-K"), slot["filed"])
                break
        if latest_10k:
            break

    return SecResult(cik=cik, name=name, periods=periods, evidence=ev,
                     shares_outstanding=shares, shares_evidence_id=shares_eid,
                     latest_10k=latest_10k, form=form, currency=currency)


# ------------------------------------------------------------------------- YAHOO


@dataclass
class PriceResult:
    price: float
    currency: str
    as_of_used: str
    high_52w: float | None
    low_52w: float | None
    volume: float | None
    avg_volume_30d: float | None
    change_30d: float | None
    evidence: list[Evidence] = field(default_factory=list)


def fetch_price(ticker: str, as_of: str) -> PriceResult:
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{urllib.parse.quote(ticker)}?range=2y&interval=1d&includePrePost=false")
    raw = _cached_get(url, {"User-Agent": YF_UA}, ttl_s=6 * 3600)
    payload = json.loads(raw)
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        raise SourceError("NO_DATA", f"Yahoo returned no price series for {ticker}")
    res = result[0]
    meta = res.get("meta", {})
    ts = res.get("timestamp") or []
    quote = (res.get("indicators", {}).get("quote") or [{}])[0]
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []

    rows = []
    for i, t in enumerate(ts):
        d = datetime.fromtimestamp(t, tz=timezone.utc).date().isoformat()
        if d > as_of:
            continue
        c = closes[i] if i < len(closes) else None
        if c is None:
            continue
        rows.append({"date": d, "close": float(c),
                     "volume": float(volumes[i]) if i < len(volumes) and volumes[i] else None})
    if not rows:
        raise SourceError("NO_DATA", f"{ticker}: no close before as_of={as_of}")

    last = rows[-1]
    window = [r["close"] for r in rows[-252:]]
    vols = [r["volume"] for r in rows[-30:] if r["volume"]]
    prev30 = rows[-31]["close"] if len(rows) > 31 else rows[0]["close"]
    currency = meta.get("currency", "USD")
    retrieved = _now()

    price_eid = f"{ticker.upper()}-YF-{last['date'].replace('-', '')}-CLOSE"
    ev = [Evidence(
        evidence_id=price_eid, source="Yahoo Finance", uri=url, published_at=last["date"],
        retrieved_at=retrieved, period=last["date"], currency=currency, unit="per share",
        excerpt=f"close={last['close']} on {last['date']}", value=last["close"],
    )]
    vol_eid = None
    if last["volume"]:
        vol_eid = f"{ticker.upper()}-YF-{last['date'].replace('-', '')}-VOL"
        ev.append(Evidence(
            evidence_id=vol_eid, source="Yahoo Finance", uri=url, published_at=last["date"],
            retrieved_at=retrieved, period=last["date"], currency=currency, unit="shares",
            excerpt=f"volume={last['volume']} on {last['date']}", value=last["volume"],
        ))

    return PriceResult(
        price=last["close"], currency=currency, as_of_used=last["date"],
        high_52w=max(window) if window else None, low_52w=min(window) if window else None,
        volume=last["volume"], avg_volume_30d=(sum(vols) / len(vols)) if vols else None,
        change_30d=(last["close"] / prev30 - 1) if prev30 else None, evidence=ev,
    )
