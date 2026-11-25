# MSFT - start here

Data cut-off **2026-11-17**. This is a materials file, not a report.

| Open this | For |
|---|---|
| `facts.jsonl` | every number, typed and cited |
| `claims.jsonl` | atomic judgements, each tied to evidence |
| `metrics.csv` | ratios with period type and formula |
| `excerpts.md` | 10-K quotes with item and URL |
| `forward.json` | assumptions and code-computed scenarios |
| `evidence.jsonl` | the full register behind every id |
| `run/manifest.json` | model, prompt hashes, sources, validation |

Facts: **76** (derived=28, reported=48). Claims: **12**. Missing sources: **1**.

## Latest four quarters (TTM)

- capex: $135.92B
- gross profit: $234.39B
- net income: $142.63B
- operating cash flow: $195.88B
- operating income: $163.19B
- revenue: $346.44B

## What is missing

- earnings-call transcript (no free public source wired; not attempted)

## Rules for using this

- A number is usable only if it appears in `facts.jsonl`.
- A sentence is usable only if every figure in it traces to an evidence id.
- `assumption` and `scenario_output` are the team's own numbers, not the company's.
