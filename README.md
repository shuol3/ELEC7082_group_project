# ELEC7082 - LLM Equity Research Agent

An LLM agent that turns one ticker into an A4 equity research note backed by live SEC
filings and market data, in about a minute, with every figure traceable to an evidence
record and re-checked by code.

```
ticker -> tool-calling agent -> SEC EDGAR + Yahoo -> code computes ratios
       -> LLM structured analysis -> validation V1-V8 -> Markdown + A4 PDF
```

**New here, or an agent picking this up cold?** Read [`BRIEF.md`](BRIEF.md) - requirements, current state, known debt and the ranked remaining work, in one page.

**Working as a team?** Start with [`TEAM.md`](TEAM.md) - Shuo Li owns the pipeline and the numbers,
Qianyi Gao the report text, Man Leong Szeto the recording. Status and open work: [`HANDOFF.md`](HANDOFF.md).
Recording plan: [`RECORDING.md`](RECORDING.md).

Two real outputs are committed in [`examples/`](examples): NVDA (5 pages) and MSFT (6 pages), A4.

## Why this is not "ask GPT to write a report"

| Risk | How it is handled |
|---|---|
| The model invents numbers | Every figure must trace to an `Evidence` record with URL, period and filing date |
| The model miscites | V1/V2 check every `[ID]`; V3 recomputes ratios from the raw evidence |
| The model fabricates price targets | V6 rejects any `$` or `%` figure that cannot be recomputed |
| The model says "margins improved" when they fell | V8 checks direction against the computed change |
| An old fiscal year is presented as current | A staleness guard rejects periods over 550 days older than `as_of` |
| The report exceeds the page limit | The A4 export asserts the 10-page cap (V7) |

A failed validation is fed back to the model for one rewrite. If it still fails, the offending
sentences are deleted and the count is reported. The pipeline never ships an untraceable number.

## Quick start

```bash
pip install -r requirements.txt
python check_api.py                    # key + tool calling + JSON mode, in ~30s
python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf
```

Output lands in `outputs/<TICKER>/`: `_report.md`, `_report.pdf`, `_research.json`.

Batch:

```bash
python run_batch.py --tickers NVDA,MSFT --as-of 2026-11-17 --pdf
```

No key configured? `--mock-llm` keeps the real data pipeline and swaps only the narrative
for a deterministic template, so the whole chain can be demonstrated offline.

### About the shared API key

`.env` is **committed on purpose**. The account behind it has no balance, only free quota,
so sharing one key is cheaper than making each team member register. If the key gets abused,
rotate it in the provider console and update `.env` - no code change is needed.

Other credentials (`*.key`, `*.pem`, `secrets.json`) remain ignored by `.gitignore`.

### Models

| Role | Model | Notes |
|---|---|---|
| Primary | `glm-4.7-flash` | free, strongest output; thinking disabled so it answers in ~1 min instead of ~3 |
| Fallback 1 | `glm-4-flash-250414` | free, fast, supports tool calling and JSON mode |
| Fallback 2 | `glm-z1-flash` | free, reasoning; no tool calling (prefetch takes over), emits `<think>` blocks that the client strips |

The chain is tried in order. When a fallback answers, the run manifest records
`llm.served_by`, so a report can never claim a model it did not use.

## What one run does

```
Stage A  tool calling   the model sees three tool specs and decides what to call
Stage B  fetch          SEC companyfacts (10-K / 20-F) + Yahoo daily closes -> Evidence records
Stage C  compute        revenue growth, margins, FCF, capex intensity, market cap, P/E (Decimal)
Stage D  analyse        one JSON-mode call over a DATA block + the schema; prose must cite [ID]
Stage E  validate       V1-V8; on failure re-prompt once, then delete the offending sentences
Stage F  render         Markdown -> A4 PDF, page-count assertion (V7)
```

The model never computes a reported figure and never chooses which numbers exist; it explains
values that code has already produced.

## Validation

| # | Check | Caught in practice |
|---|---|---|
| V1 | every cited ID exists | invented IDs; cross-ticker leakage |
| V2 | the evidence behind each metric exists | empty references from missing line items |
| V3 | ratios recomputed from the evidence register | tampered metrics |
| V4 | disclaimer present | - |
| V5 | numbers in the narrative appear in the data block | 33.0% written as 33.1% |
| V6 | money / percentages / bps are recomputable | a fabricated `$400` target; a wrong 500 bps claim |
| V7 | PDF is at most 10 pages | - |
| V8 | direction matches the computed change | "margins improved" while gross margin fell 392 bps |

Derived figures are allowed: year-over-year deltas, growth rates, per-year margins and bps moves
are all recomputed from the evidence, so the model may do arithmetic as long as it is reproducible.

## Layout

```
prompts/                  the prompts - the graded artefact
  00_prompt_transcript.md   what a model actually received in one real run
  10_tool_agent.md          stage A system prompt
  20_analyst_system.md      stage D system prompt (the red lines live here)
  30_output_schema.md       the JSON contract
  40_repair.md              the rewrite instruction
company_research/
  models.py             Evidence / Metric, the shared contract
  cli.py                command-line entry point
  live/
    sources.py          SEC EDGAR + Yahoo (the only network layer)
    tools.py            three tools + unified envelope
    llm.py              OpenAI-compatible client, retry chain, JSON cleanup
    agents.py           orchestration + V1-V8 + repair/redact
    report.py           11-section note
    pdf.py              A4 rendering + page assertion
tests/                  7 tests
examples/               two real generated notes (PDF + MD)
check_api.py            30-second capability probe
run_batch.py            multi-company runner
```

## Calling it

Command line:

```bash
python -m company_research --ticker NVDA --as-of 2026-11-17 [--pdf] [--mock-llm] [--output-dir DIR]
```

`--as-of` is the data cut-off, not "today": only filings filed on or before that date and prices
up to that date are used, so re-running the same `as_of` reproduces the same note.

From Python:

```python
from company_research.live import run, llm

llm.load_dotenv(".env")
result = run("NVDA", "2026-11-17", make_pdf=True)   # or mock=True
print(result.validation["ok"], result.report_path)
```

Exit codes: `0` validation passed, `1` validation failed (the report is still written),
`2` data-source or authentication problem.

## Coverage

| Status | Companies |
|---|---|
| Verified | NVDA, MSFT (6 and 5 A4 pages) |
| Data available | AAPL, CSCO, PLTR |
| Not supported | A-shares, Korean, Taiwanese and Tokyo listings - they do not file annual XBRL with the SEC |

A ticker that reports only quarterly (10-Q) or a non-USD filer with an unusual tag set will raise
`NO_DATA` rather than produce a wrong report. That is a data-source boundary, not a bug.

## FAQ

**`AUTH: LLM_API_KEY is not set`** - `.env` is missing. It ships with the repo; re-clone or restore it.

**`NO_DATA`** - no annual XBRL for that filer (only 10-Q, or not a US registrant). Try another ticker.

**`STALE`** - the newest fiscal year is over 550 days older than `as_of`. This is a guard, not a failure:
it means the filer stopped tagging the item or switched to 10-Q only.

**`V7 PDF not generated`** - no Chrome/Edge on the machine, or a sandbox blocks launching it.
The Markdown is still written.

**"data unavailable" in the report** - correct behaviour. The agent declares a gap instead of
inventing a figure.

## Status

Course project, deadline 2026-11-29. Working prototype, not a complete deliverable - see
[HANDOFF.md](HANDOFF.md) for what remains and who owns what.
