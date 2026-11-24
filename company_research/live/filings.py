"""10-K narrative sections: Item 1 (Business), 1A (Risk Factors), 7 (MD&A).

The XBRL API only gives numbers. The narrative lives in the filing's primary HTML
document, so this module fetches that document, splits it into lines at block-level
tags, and locates the three items by their headings.

Only NVDA and MSFT are targeted. This is not a general-purpose filing crawler: the
heading matcher tolerates the ligature artefacts both filers produce ("B USINESS",
"RIS K FACTORS"), and nothing else.
"""

from __future__ import annotations

import html as _html
import json
import re
from dataclasses import dataclass, field

from . import sources

UA = sources.SEC_UA

BLOCK = re.compile(r"(?is)</?(p|div|br|tr|li|h[1-6]|table)\b[^>]*>")
CANDIDATE = re.compile(r"(?i)^item\s*(\d+[a-c]?)\s*[\.\-:]\s*([A-Za-z][A-Za-z\s'\u2019\-]{3,})$")

WANTED = {"1": "Business", "1A": "Risk Factors", "7": "MD&A"}


@dataclass
class Section:
    item: str
    title: str
    paragraphs: list[str]
    line_start: int
    line_end: int


@dataclass
class Filing:
    ticker: str
    form: str
    accession: str
    filed: str
    period_end: str
    url: str
    sections: dict[str, Section] = field(default_factory=dict)


def _lines(raw: str) -> list[str]:
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = BLOCK.sub("\n", raw)
    text = _html.unescape(re.sub(r"(?is)<[^>]+>", " ", raw))
    text = re.sub(r"[ \t\xa0]+", " ", text)
    out = []
    for line in text.split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            out.append(line)
    return out


def _headings(lines: list[str]) -> list[tuple[int, str]]:
    """Line index -> item number, for headings that are followed by real prose.

    The table of contents lists every item too, but its entries are followed by more
    contents lines, so the 'next three lines are long' test removes them.
    """
    found = []
    for i, line in enumerate(lines):
        if len(line) > 130:
            continue
        m = CANDIDATE.match(line)
        if not m:
            continue
        if len(" ".join(lines[i + 1:i + 4])) < 200:
            continue
        found.append((i, m.group(1).upper()))
    return found


def _paragraphs(lines: list[str], start: int, end: int) -> list[str]:
    out = []
    for line in lines[start + 1:end]:
        if len(line) < 240 or len(line) > 2000:
            continue
        if re.match(r"(?i)^(table of contents|\d+|part\s+[ivx]+)$", line):
            continue
        if re.search(r"(?i)^item\s*\d", line):
            continue
        if line.count("$") > 12 or sum(c.isdigit() for c in line) > len(line) * 0.35:
            continue  # table rows, not prose
        out.append(line)
    return out


def _latest_10k(ticker: str, as_of: str) -> dict:
    cik, name = sources.resolve_cik(ticker)
    raw = sources._cached_get(f"https://data.sec.gov/submissions/CIK{cik}.json",
                              {"User-Agent": UA}, ttl_s=86400)
    data = json.loads(raw)
    recent = data["filings"]["recent"]
    rows = list(zip(recent["form"], recent["accessionNumber"], recent["filingDate"],
                    recent["primaryDocument"], recent["reportDate"]))
    for form, acc, filed, doc, period_end in rows:
        if form != "10-K" or filed > as_of:
            continue
        return {
            "cik": cik, "name": name, "form": form, "accession": acc,
            "filed": filed, "period_end": period_end, "document": doc,
            "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                   f"{acc.replace('-', '')}/{doc}",
        }
    raise sources.SourceError("NO_DATA", f"{ticker}: no 10-K filed on or before {as_of}")


def fetch_10k(ticker: str, as_of: str) -> Filing:
    meta = _latest_10k(ticker, as_of)
    raw = sources._cached_get(meta["url"], {"User-Agent": UA}, ttl_s=7 * 86400).decode(
        "utf-8", errors="replace")
    lines = _lines(raw)
    heads = _headings(lines)

    filing = Filing(ticker=ticker.upper(), form=meta["form"], accession=meta["accession"],
                    filed=meta["filed"], period_end=meta["period_end"], url=meta["url"])

    for item, title in WANTED.items():
        idx = next((k for k, (_, label) in enumerate(heads) if label == item), None)
        if idx is None:
            continue  # reported later as a missing source
        start = heads[idx][0]
        end = next((heads[j][0] for j in range(idx + 1, len(heads)) if heads[j][1] != item),
                   len(lines))
        paras = _paragraphs(lines, start, end)
        if paras:
            filing.sections[item] = Section(item=item, title=title, paragraphs=paras,
                                            line_start=start, line_end=end)
    return filing


def select_excerpts(section: Section, limit: int = 3, maxlen: int = 1200) -> list[dict]:
    """A bounded, deduplicated sample of a section, each with a locator."""
    picked: list[dict] = []
    seen: set[str] = set()
    for i, para in enumerate(section.paragraphs):
        key = para[:80].lower()
        if key in seen:
            continue
        seen.add(key)
        text = para if len(para) <= maxlen else para[:maxlen].rsplit(" ", 1)[0] + " ..."
        picked.append({
            "item": section.item,
            "title": section.title,
            "text": text,
            "locator": f"Item {section.item}, paragraph {i + 1}/{len(section.paragraphs)}",
        })
        if len(picked) >= limit:
            break
    return picked


def evidence_for(filing: Filing, excerpt: dict, index: int):
    """Wrap an excerpt as an Evidence record. Text evidence carries the paragraph itself."""
    from ..models import Evidence
    return Evidence(
        evidence_id=f"{filing.ticker}-SEC-{filing.period_end[:4]}-10K-{excerpt['item']}-{index:02d}",
        source=f"SEC EDGAR 10-K Item {excerpt['item']} ({excerpt['title']})",
        uri=filing.url,
        published_at=filing.filed,
        retrieved_at=sources._now(),
        period=excerpt["locator"],
        currency="USD",
        unit="text",
        excerpt=excerpt["text"][:600],
        value=None,
    )
