import json
from pathlib import Path
from .analysis import DeterministicAnalyzer
from .report import render_markdown
from .sources import FixtureSource
from .validation import validate

def run(ticker, as_of, output_dir, fixture_path, formats=("markdown", "json")):
    root = Path(__file__).resolve().parents[1]
    output_dir = Path(output_dir).resolve()
    if output_dir != root and root not in output_dir.parents:
        raise ValueError("output directory must remain inside the project root")
    output_dir.mkdir(parents=True, exist_ok=True)
    snapshot = FixtureSource(Path(fixture_path)).load(ticker, as_of)
    analysis = DeterministicAnalyzer().analyze(snapshot)
    report = render_markdown(snapshot, analysis)
    result = validate(snapshot, analysis, report)
    if not result.ok:
        raise ValueError("Validation failed: " + "; ".join(result.errors))
    stem = f"{ticker}_{as_of}"
    md_path, json_path = output_dir / f"{stem}_report.md", output_dir / f"{stem}_research.json"
    paths = [p for p, fmt in ((md_path, "markdown"), (json_path, "json")) if fmt in formats]
    existing = [str(p) for p in paths if p.exists()]
    if existing:
        raise FileExistsError("refusing to overwrite existing artifacts: " + ", ".join(existing))
    if "markdown" in formats:
        md_path.write_text(report, encoding="utf-8")
    payload = {
        "ticker": ticker, "as_of": as_of, "source_status": snapshot.source_status,
        "valid": result.ok,
        "metrics": [{"name": m.name, "value": str(m.value) if m.value is not None else None,
                     "evidence_ids": list(m.evidence_ids)} for m in analysis.metrics],
    }
    if "json" in formats:
        json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return md_path, json_path
