from .models import Analysis, CompanySnapshot

def render_markdown(snapshot: CompanySnapshot, analysis: Analysis) -> str:
    lines = [
        f"# {snapshot.name} ({snapshot.ticker}) Research Prototype", "",
        "> **Illustrative offline sample data — not live market data and not investment advice.**", "",
        f"- As of: `{snapshot.as_of}`", f"- Source status: `{snapshot.source_status}`",
        f"- Currency: `{snapshot.currency}`", "", "## Executive Summary", "",
        "This is a deterministic prototype report. Facts, inferences, and limitations are separated for review.",
        "", "## Market Snapshot", "", f"- Price: {snapshot.market['price']} {snapshot.currency} [E001]",
        f"- Volume: {snapshot.market['volume']} [E002]", "", "## Metrics", "",
        "| Metric | Value | Formula | Evidence |", "|---|---:|---|---|",
    ]
    for m in analysis.metrics:
        value = "data unavailable" if m.value is None else f"{m.value:.4f}"
        citations = ", ".join(f"[{x}]" for x in m.evidence_ids)
        lines.append(f"| {m.name} | {value} | `{m.formula}` | {citations} |")
    lines += ["", "## Facts", ""]
    lines += [f"- {x['text']} " + " ".join(f"[{i}]" for i in x["evidence_ids"]) for x in analysis.facts]
    lines += ["", "## Inferences", ""]
    lines += [f"- {x['text']} " + " ".join(f"[{i}]" for i in x["evidence_ids"]) for x in analysis.inferences]
    lines += ["", "## Assumptions", ""] + [f"- {x['text']}" for x in analysis.assumptions]
    lines += ["", "## Limitations", ""] + [f"- {x}" for x in analysis.limitations]
    lines += ["", "## Evidence Register", "", "| ID | Source | Period | Excerpt |", "|---|---|---|---|"]
    lines += [f"| {e.evidence_id} | {e.source} | {e.period} | {e.excerpt} |" for e in snapshot.evidence]
    return "\n".join(lines) + "\n"
