import re
from .models import Analysis, CompanySnapshot, ValidationResult

def validate(snapshot: CompanySnapshot, analysis: Analysis, report: str = "") -> ValidationResult:
    errors, warnings = [], []
    ids = {e.evidence_id for e in snapshot.evidence}
    if len(ids) != len(snapshot.evidence):
        errors.append("Evidence IDs must be unique")
    if snapshot.source_status != "illustrative_fixture":
        warnings.append("Source is not live data")
    for metric in analysis.metrics:
        missing = set(metric.evidence_ids) - ids
        if missing:
            errors.append(f"Metric {metric.name} cites unknown evidence: {sorted(missing)}")
        if metric.value is not None and not metric.value.is_finite():
            errors.append(f"Metric {metric.name} is not finite")
    tokens = set(re.findall(r"\[(E\d+)\]", report))
    unknown = tokens - ids
    if unknown:
        errors.append(f"Report cites unknown evidence: {sorted(unknown)}")
    if "Illustrative offline sample data" not in report:
        errors.append("Report must contain illustrative-data disclaimer")
    return ValidationResult(not errors, tuple(errors), tuple(warnings))
