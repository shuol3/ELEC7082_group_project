# Materials schema

Every run writes one frozen directory. Nothing in it is a report: it is the raw material a
writer turns into one. Frozen means never overwritten - a new run gets a new `--version`.

```
materials/<as_of>_<version>/
  INDEX.md                 what exists, what is missing, per company
  NVDA/
    START_HERE.md          the only file a reader must open first
    facts.jsonl            every number, typed and cited
    claims.jsonl           atomic judgements, each tied to evidence
    metrics.csv            ratios with period type and formula
    excerpts.md            verbatim 10-K quotes with item and locator
    forward.json           assumptions, catalysts, code-computed scenarios
    evidence.jsonl         the full register behind every id
    run/
      manifest.json        as_of, version, model, prompt hashes, sources, coverage, validation
      tool_trace.json      the real tool calls, in order
      prompt_transcript.md the exact messages sent to the model
      validation.json      V1-V8 result for this bundle
      repair_trace.json    whether a re-prompt happened (and why not, on this path)
```

## facts.jsonl

One fact per line, identical fields on every line:

| Field | Meaning |
|---|---|
| `id` | `NVDA-F001`; unique within the bundle |
| `ticker` | company |
| `kind` | **reported** (filed), **derived** (computed by code), **guidance** (company's forward statement), **assumption** (the team's), **scenario_output** (result of applying an assumption) |
| `statement` | human-readable label, e.g. "gross margin FY2026" |
| `value` | number; `null` when not applicable |
| `unit` | `USD`, `ratio`, ... |
| `currency` | `USD` |
| `period` | `FY2026`, `FY2027Q1`, `TTM` |
| `evidence_ids` | the ids that support the value |
| `formula` | required for `derived`, empty otherwise |
| `assumption_ids` | populated for `scenario_output` only |
| `source_locator` | where it came from, in words |

Rules: `reported` always has an evidence id; `derived` always has a formula; `guidance` must
come from a filing quote; `assumption` never carries an evidence id (it is ours, not theirs).

## claims.jsonl

| Field | Meaning |
|---|---|
| `claim_id` | `NVDA-C001` |
| `text` | one judgement, one or two sentences |
| `type` | `fact` or `inference` |
| `kind` | `claim` (kept for schema symmetry) |
| `fact_ids` | reserved; not populated yet |
| `evidence_ids` | ids the model actually cited, filtered to ids that exist |
| `confidence` | `high` / `medium` / `low` |
| `needs_human_review` | `true` when the model cited nothing we recognise |

A claim with an empty `evidence_ids` is not automatically wrong - it is flagged, and a human
decides. Silent acceptance is what we are avoiding.

## metrics.csv

`metric, period_type, period, value, unit, formula, evidence_ids`, where `period_type` is
`annual` or `ttm`. Quarterly figures live in `facts.jsonl` (and in `quarters` inside the
manifest), never mixed into the annual series.

## forward.json

- `guidance`: empty by default. Populated only from a filing quote that is a company forecast,
  with its evidence id.
- `catalysts[]`: text, horizon, evidence ids, and a `falsifier` - the observation that would
  prove the catalyst wrong.
- `assumptions[]`: `{assumption_id, case, revenue_growth, operating_margin, basis}`. The `basis`
  field always says "analyst assumption, not company guidance".
- `scenarios`: revenue, operating income and free cash flow **computed by code** from the
  assumptions, plus the formula used.

No price target appears anywhere. Scenarios are operating-level.

## Missing sources

`manifest.json.missing` and `START_HERE.md` both list what could not be obtained - today that
is the earnings-call transcript. A missing source is stated, never filled with model memory.
