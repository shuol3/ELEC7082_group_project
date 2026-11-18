"""Tool layer: the functions exposed to the LLM.

The LLM only names a tool and its arguments; execution and error handling live here.
Every tool returns the same envelope and never raises at the LLM:
    {"ok": bool, "data": ..., "evidence": [...], "error": {"code","message"} | None}
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from . import sources


SPECS = [
    {
        "type": "function",
        "function": {
            "name": "get_price",
            "description": "Latest close, volume, 52-week high/low and 30-day change as of as_of.",
            "parameters": {
                "type": "object",
                "properties": {"ticker": {"type": "string", "description": "ticker symbol, e.g. AAPL"}},
                "required": ["ticker"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_financials",
            "description": "Annual figures for the last N fiscal years (revenue, gross profit, operating income, net income, operating cash flow, capex), all from SEC 10-K filings.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string"},
                    "years": {"type": "integer", "description": "how many years back, 2-4, default 3"},
                },
                "required": ["ticker"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_ratio",
            "description": "Safely compute a ratio, handling division by zero. Used for P/E, margins and the like.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "ratio name, e.g. pe / gross_margin"},
                    "numerator": {"type": "number"},
                    "denominator": {"type": "number"},
                },
                "required": ["name", "numerator", "denominator"],
            },
        },
    },
]


@dataclass
class Toolbox:
    """One instance per run; caches results so each endpoint is hit once."""

    as_of: str
    log: list[dict] = field(default_factory=list)
    _price: sources.PriceResult | None = None
    _sec: sources.SecResult | None = None

    def _record(self, name: str, args: dict, ok: bool, note: str) -> None:
        self.log.append({"tool": name, "args": args, "ok": ok, "note": note})

    # -- tool implementations ---------------------------------------------
    def _get_price(self, ticker: str) -> dict:
        if self._price is None:
            self._price = sources.fetch_price(ticker, self.as_of)
        p = self._price
        return {
            "ticker": ticker.upper(), "price": p.price, "currency": p.currency,
            "as_of_used": p.as_of_used, "high_52w": p.high_52w, "low_52w": p.low_52w,
            "volume": p.volume, "avg_volume_30d": p.avg_volume_30d, "change_30d": p.change_30d,
        }

    def _get_financials(self, ticker: str, years: int = 3) -> dict:
        years = max(2, min(4, int(years)))
        if self._sec is None:
            self._sec = sources.fetch_fundamentals(ticker, self.as_of, years=4)
        sec = self._sec
        keep = sec.periods[:years]
        return {
            "ticker": ticker.upper(), "company_name": sec.name, "cik": sec.cik,
            "periods": [
                {k: v for k, v in slot.items() if not k.endswith("__tag") and not k.endswith("__accn")}
                for slot in keep
            ],
            "shares_outstanding": sec.shares_outstanding,
            "units": "USD (raw, not millions)",
        }

    @staticmethod
    def _calculate_ratio(name: str, numerator: float, denominator: float) -> dict:
        try:
            n, d = Decimal(str(numerator)), Decimal(str(denominator))
        except (InvalidOperation, TypeError):
            return {"name": name, "value": None, "status": "bad_input"}
        if d == 0:
            return {"name": name, "value": None, "status": "divide_by_zero"}
        return {"name": name, "value": float(n / d), "status": "available"}

    # -- single entry point ------------------------------------------------
    def call(self, name: str, args: dict) -> dict:
        try:
            if name == "get_price":
                data = self._get_price(args["ticker"])
                self._record(name, args, True, "ok")
                return {"ok": True, "data": data, "evidence": self._evidence_ids(), "error": None}
            if name == "get_financials":
                data = self._get_financials(args["ticker"], args.get("years", 3))
                self._record(name, args, True, "ok")
                return {"ok": True, "data": data, "evidence": self._evidence_ids(), "error": None}
            if name == "calculate_ratio":
                data = self._calculate_ratio(args["name"], args["numerator"], args["denominator"])
                self._record(name, args, data["status"] == "available", data["status"])
                return {"ok": data["status"] == "available", "data": data, "evidence": [], "error": None}
            raise sources.SourceError("BAD_ARG", f"unknown tool {name}")
        except sources.SourceError as exc:
            self._record(name, args, False, exc.code)
            return {"ok": False, "data": None, "evidence": [], "error": {"code": exc.code, "message": exc.message}}
        except (KeyError, TypeError, ValueError) as exc:
            self._record(name, args, False, "BAD_ARG")
            return {"ok": False, "data": None, "evidence": [], "error": {"code": "BAD_ARG", "message": str(exc)}}

    def _evidence_ids(self) -> list[str]:
        ids: list[str] = []
        if self._price:
            ids += [e.evidence_id for e in self._price.evidence]
        if self._sec:
            ids += [e.evidence_id for e in self._sec.evidence]
        return ids

    # -- consumed by the caller --------------------------------------------
    def all_evidence(self):
        ev = []
        if self._price:
            ev += self._price.evidence
        if self._sec:
            ev += self._sec.evidence
        return ev

    def fused(self) -> dict:
        """Fuse everything fetched so far into the payload for the structured stage."""
        out: dict = {"as_of": self.as_of}
        if self._price:
            p = self._price
            out["market"] = {
                "price": p.price, "currency": p.currency, "as_of_used": p.as_of_used,
                "high_52w": p.high_52w, "low_52w": p.low_52w, "volume": p.volume,
                "avg_volume_30d": p.avg_volume_30d, "change_30d": p.change_30d,
            }
        if self._sec:
            out["company_name"] = self._sec.name
            out["shares_outstanding"] = self._sec.shares_outstanding
            out["periods"] = [
                {k: v for k, v in s.items() if not k.endswith("__tag") and not k.endswith("__accn")}
                for s in self._sec.periods
            ]
        return out


def tool_log_json(log: list[dict]) -> str:
    return json.dumps(log, ensure_ascii=False, indent=2)
