# ELEC7082 - LLM Research Materials Generator

An LLM agent that reads a US company's SEC filings and market data and produces a **frozen,
cited materials bundle** a human can write a report from - not a report.

```
ticker
  -> tool-calling agent (real function calling)
  -> SEC EDGAR XBRL (10-K, 10-Q) + the 10-K's own narrative + Yahoo prices
  -> every figure becomes an Evidence record: url, period, filing date, excerpt
  -> code computes annual ratios, single quarters, YTD, TTM
  -> the model writes atomic claims and scenario assumptions (nothing numeric)
  -> V1-V8 validation, then a versioned bundle under materials/
```

Why it is built this way: the report belongs to a teammate, the numbers cannot be delegated.
So the pipeline stops at material that is traceable and frozen, and the writing is a separate,
human step.

**New to the repo?** Read [`BRIEF.md`](BRIEF.md) (what the course asks and what the bundle must
satisfy), then [`docs/MATERIALS_SCHEMA.md`](docs/MATERIALS_SCHEMA.md) (the file contract).
**Working as a team?** [`TEAM.md`](TEAM.md). **Status:** [`HANDOFF.md`](HANDOFF.md).

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env            # then fill LLM_API_KEY (a free-tier key works)
python check_api.py             # key + tool calling + JSON mode, ~30s

python -m company_research --ticker NVDA --as-of 2026-11-17
python run_batch.py --tickers NVDA,MSFT --as-of 2026-11-17
```

Output: `materials/<as_of>_<version>/<TICKER>/`, entry point `START_HERE.md`.

A frozen version is never overwritten - a new run needs `--version v2`. That is deliberate:
a teammate may already be quoting this bundle.

No quota to spend? `--mock-llm` keeps real data and swaps the claims for a deterministic stub,
and the manifest marks the run `is_mock: true`.

## What one bundle contains

| File | What it is |
|---|---|
| `START_HERE.md` | the reading entry point: what is here, what is missing, how to use it |
| `facts.jsonl` | every number, typed `reported / derived / guidance / assumption / scenario_output`, each with evidence ids and a formula where derived |
| `claims.jsonl` | 8-15 atomic judgements from the model, each citing evidence; unsupported ones flagged `needs_human_review` |
| `metrics.csv` | annual and TTM ratios with `period_type`, formula and evidence |
| `excerpts.md` | verbatim 10-K quotes (Item 1 Business, 1A Risk Factors, 7 MD&A) with locator and filing URL |
| `forward.json` | catalysts with falsifiers, explicit assumptions, and scenarios computed by code - no price target |
| `evidence.jsonl` | the full register: SEC XBRL facts, quarterly facts, 10-K excerpts, prices |
| `run/` | manifest (model, prompt hashes, sources, coverage, validation), tool trace, the exact prompt sent, validation and repair trace |

## Validation (V1-V8)

| # | Check |
|---|---|
| V1 | every cited id exists |
| V2 | the evidence behind each metric exists |
| V3 | ratios recomputed from the raw evidence (1e-6) |
| V4 | disclaimer present |
| V5 | numbers in the narrative appear in the data block (soft) |
| V6 | money / percentages / bps are recomputable from reported or derived values |
| V7 | PDF page cap - legacy report path only |
| V8 | a claim's direction matches the computed change ("margins improved" while they fell) |

On the materials path a failed check is recorded in `run/validation.json`; nothing is silently
deleted, because a human is going to read this.

## Coverage today

| Source | Status |
|---|---|
| Yahoo prices, 52-week range, volume, 30-day change | done |
| SEC 10-K / 20-F annual XBRL | done |
| SEC 10-Q single quarters + YTD + derived Q4 + TTM | done |
| 10-K narrative: Item 1 Business, Item 1A Risk Factors, Item 7 MD&A | done |
| Earnings-call transcripts | **not implemented** - named in `missing`, never filled with model memory |
| Peer valuation | not implemented (out of scope) |

Companies: NVDA and MSFT. The collectors are targeted at those two filers, not a general
crawler; a ticker without annual XBRL raises `NO_DATA` rather than producing a wrong bundle.

## Models

| Role | Model | Notes |
|---|---|---|
| Primary | `glm-4.7-flash` | free; `thinking: disabled` makes it answer in ~1 min instead of ~3 |
| Keys | `LLM_API_KEY` + `LLM_FALLBACK_API_KEYS` | a dead or exhausted key hands over to the reserve; `manifest.model.served_key` records a hash, never the key |
| Fallback | `glm-4-flash-250414`, `glm-z1-flash` | tried in order on 429/timeout; `manifest.model.served_by` records who actually answered |

## Legacy report path

The old Markdown+A4 report still works and is used by the recording:

```bash
python -m company_research --ticker NVDA --as-of 2026-11-17 --legacy-report --pdf
```

It is maintained, not developed, and no sample reports are committed: run it when you need a PDF.

## Layout

```
prompts/                the four prompts + index (the graded artefact)
company_research/
  models.py             Evidence / Metric contract
  cli.py                materials (default) or --legacy-report
  live/
    sources.py          SEC EDGAR + Yahoo, disk cache, staleness guard
    filings.py          10-K narrative: heading match, sections, excerpts
    quarters.py         single quarters, YTD, derived Q4, TTM
    tools.py            three model-facing tools
    llm.py              OpenAI-compatible client, model chain, JSON cleanup
    agents.py           metrics, validation V1-V8, claims analysis
    pipeline.py         materials orchestration + frozen writer
    materials.py        the file contract: facts, claims, forward, index
    report.py, pdf.py   legacy report renderer
tests/                  15 tests
materials/              generated bundles (committed, frozen)
docs/                   MATERIALS_SCHEMA.md, COURSE_MAPPING.md
```

## Status

Course project, deadline 2026-11-29. The pipeline, the ten-K/ten-Q collectors and the materials
contract are implemented and tested. The recording and the final report text are other people's
deliverables - see [`HANDOFF.md`](HANDOFF.md).
