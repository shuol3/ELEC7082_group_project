# ELEC7082 - LLM Research Materials Generator

An LLM agent that reads a US company's SEC filings and market data and produces a **frozen,
cited materials bundle** a human writes a report from - not a report itself.

Deadline **2026-11-29**. Course project, 30% of the grade. Companies: **NVDA** and **MSFT**.

```
ticker
  -> tool-calling agent (real function calling, trace committed)
  -> SEC EDGAR XBRL (10-K annual, 10-Q quarterly) + the 10-K's own narrative + Yahoo prices
  -> every figure becomes an Evidence record: url, period, filed date, excerpt
  -> code computes annual ratios, single quarters, YTD, TTM in Decimal
  -> one JSON-mode call: the model writes atomic claims and scenario assumptions only
  -> V1-V8 validation, one repair round on failure
  -> frozen bundle: materials/<as_of>_<v>/<TICKER>/
```

The report belongs to a teammate; the numbers cannot be delegated. So the pipeline stops at
material that is traceable and frozen, and the writing is a separate human step.

## Progress

| Deliverable | State |
|---|---|
| Source code + prompts | **done** - ~2,300 LOC, 15 tests green |
| One report per company (<=10 A4 pages) | **not started** - the writing is Qianyi Gao's task; material is ready |
| Recording (<=10 minutes) | **not started** - Man Leong Szeto owns it |
| Data + materials pipeline | **done** - NVDA 8 claims, MSFT 12 claims, both frozen and validated |

Implemented and verified: tool-calling gather, 10-K narrative (Item 1 / 1A / 7), 10-Q quarters
with derived Q4 and TTM, typed facts, atomic claims, forward assumptions with code-computed
scenarios, V1-V8 validation, one real repair round, dual API keys, frozen bundles.

Not implemented, and named in every bundle's `missing`: earnings-call transcripts.

Known gaps: `forward.json.guidance` is empty (no guidance extraction yet); scenario assumptions
fall back to a fixed table when the model omits them; the legacy report renderer is maintained
for the recording only.

## Quick start

```bash
pip install -r requirements.txt
# .env already ships with a working free-tier key - nothing to configure
python check_api.py             # key + tool calling + JSON mode, ~30s

python -m company_research --ticker NVDA --as-of 2026-11-17
python run_batch.py --tickers NVDA,MSFT --as-of 2026-11-17

# saving quota? real data, templated claims, marked is_mock in the manifest
python -m company_research --ticker NVDA --as-of 2026-11-17 --mock-llm
```

Output: `materials/<as_of>_<version>/<TICKER>/`, entry point `START_HERE.md`.
A frozen version is never overwritten - a re-run needs `--version v2`.
`--mock-llm` keeps real data and swaps the claims for a deterministic stub, and the manifest
marks the run `is_mock: true`.

The legacy report path still works and is what the recording uses:

```bash
python -m company_research --ticker NVDA --as-of 2026-11-17 --legacy-report --pdf
```

## What one bundle contains

```
materials/2026-11-17_v1/
  INDEX.md                 what exists, what is missing, per company
  NVDA/
    START_HERE.md          the reading entry point
    facts.jsonl            every number, typed and cited
    claims.jsonl           atomic judgements, each tied to evidence
    metrics.csv            ratios with period type and formula
    excerpts.md            verbatim 10-K quotes with item and locator
    forward.json           assumptions, catalysts, code-computed scenarios
    evidence.jsonl         the register behind every id
    run/
      manifest.json        as_of, version, model, prompt hashes, sources, coverage
      tool_trace.json      the tool calls the model chose
      prompt_transcript.md the exact messages sent
      validation.json      V1-V8 for this bundle
      repair_trace.json    whether a re-prompt happened, and what changed
  MSFT/ ...
```

**facts.jsonl** - one fact per line, identical fields on every line: `id`, `ticker`, `kind`,
`statement`, `value`, `unit`, `currency`, `period`, `evidence_ids`, `formula`, `assumption_ids`,
`source_locator`. `kind` is **reported** (filed) or **derived** (computed by code); a derived fact
always carries a formula. `guidance`, `assumption` and `scenario_output` never enter this file -
they live in `forward.json`, so one number has exactly one home.

**claims.jsonl** - `claim_id`, `ticker`, `text`, `type` (`fact` or `inference`), `evidence_ids`,
`confidence`, `needs_human_review`. The model may cite only ids that already exist; a claim with
no recognised citation is flagged for a human, never silently deleted.

**metrics.csv** - `metric, period_type, period, value, unit, formula, evidence_ids`, where
`period_type` is `annual` or `ttm`. Quarterly figures stay in `facts.jsonl`; the annual series is
never mixed with them.

**forward.json** - `guidance` (empty until extraction is wired), `catalysts[]` with a `falsifier`
each, `assumptions[]` (`revenue_growth`, `operating_margin`, basis "analyst assumption, not
company guidance"), and `scenarios` computed by code from those assumptions. **No price target
appears anywhere.**

Missing sources are listed in `manifest.json.missing` and in `START_HERE.md` - stated, never
filled with model memory.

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

On the materials path a failed check is recorded in `run/validation.json`, and one repair round
hands the errors back to the model. Nothing is silently deleted, because a human reads this next.

## Data coverage

| Source | Status |
|---|---|
| Yahoo prices, 52-week range, volume, 30-day change | done |
| SEC 10-K / 20-F annual XBRL | done |
| SEC 10-Q single quarters, YTD, derived Q4, TTM | done |
| 10-K narrative: Item 1 Business, Item 1A Risk Factors, Item 7 MD&A | done (9 quoted excerpts per company) |
| Earnings-call transcripts | **not implemented** - named in `missing` |
| Peer valuation | out of scope |

The collectors target NVDA and MSFT, not a general crawler: a ticker without annual XBRL raises
`NO_DATA` rather than producing a wrong bundle.

## Models and keys

| Role | Setting | Notes |
|---|---|---|
| Primary model | `glm-4.7-flash` | free; `thinking: disabled` answers in ~1 min instead of ~3 |
| Model fallbacks | `glm-4-flash-250414`, `glm-z1-flash` | tried in order on 429/timeout |
| Keys | `LLM_API_KEY` + `LLM_FALLBACK_API_KEYS` | a dead or exhausted key hands over to the reserve |

`manifest.json` records `model.served_by` and `model.served_key` - a sha1 prefix of whichever key
answered, never the key itself.

**The key is in `.env`, committed on purpose.** The handoff needs a key that works on a fresh
clone, the account holds free quota only, and both keys are revoked in the GLM console when the
project ends. The repository is public, so treat the quota as expendable: if it runs dry, either
swap in the reserve key or run with `--mock-llm`.

## Prompts

Four prompts, all versioned by content hash in each bundle's manifest.

| File | Role | Sent as | Hash |
|---|---|---|---|
| `prompts/10_tool_agent.md` | data gathering | `system` of call 1 | `3afe075e` |
| `prompts/20_analyst_system.md` | claims and assumptions | `system` of call 2 | `73421003` |
| `prompts/30_output_schema.md` | output contract | end of the `user` message of call 2 | `4e1e043b` |
| `prompts/40_repair.md` | self-correction | call 3, only when validation fails | `a123c36d` |

The prompt actually sent is written per run to `run/prompt_transcript.md`, so it cannot drift
from what the code claims.

## How this maps to the course

| Course idea (Lecture 1 / 6 / 10) | Where it lives |
|---|---|
| Prompt engineering: structured output, citation rules, allow "unknown", versioned prompts, temperature 0 | `prompts/`, `live/agents.py`, `live/llm.py` |
| Real tool / function calling: the model names the tool, code executes it | `live/tools.py`, `live/agents.py::gather`, `run/tool_trace.json` |
| Math layer: report values, quarters, TTM, ratios and scenarios computed by code | `live/agents.py::compute_metrics`, `live/quarters.py`, `live/materials.py::build_forward` |
| Self-correction without unbounded retries | `prompts/40_repair.md`, `live/pipeline.py` (one round, traced) |
| Human-in-the-loop: a review queue, not "validation passed = correct" | `claims.jsonl::needs_human_review`, `manifest.json.missing` |
| Memory / reproducibility: cache, manifest, frozen evidence pack, versioning | `sources._cached_get`, `--version`, never-overwrite rule |
| RAG | not implemented - the lecture marks it optional; section location is a deterministic heading match |
| No price prediction | `prompts/20_analyst_system.md` rule 6, `build_forward` |
| Adapt rather than build | `live/llm.py`: API models, no training |

There is deliberately no Writer agent: the writer is a human teammate, and a second LLM writing
numbers would only add a second source of truth.

## Layout

```
prompts/                the four prompts (the graded artefact)
company_research/
  models.py             Evidence / Metric contract
  cli.py                materials (default) or --legacy-report
  live/
    sources.py          SEC EDGAR + Yahoo, disk cache, staleness guard
    filings.py          10-K narrative: heading match, sections, excerpts
    quarters.py         single quarters, YTD, derived Q4, TTM
    tools.py            the model-facing tools
    llm.py              OpenAI-compatible client, model + key chains
    agents.py           metrics, validation V1-V8, gather, claims analysis
    pipeline.py         materials orchestration, repair, frozen writer
    materials.py        the file contract: facts, claims, forward, index
    report.py, pdf.py   legacy report renderer (recording only)
tests/                  15 tests
materials/              frozen bundles (committed)
```

## Team and what is left

| Person | Owns | Done when |
|---|---|---|
| **Shuo Li** | pipeline, prompts, materials bundle | two bundles frozen, tests green |
| **Qianyi Gao** | the report text | `NVDA_final.md` and `MSFT_final.md`, every figure cited, <=10 A4 pages |
| **Man Leong Szeto** | the recording | <=10 minutes, plays, shows one real run |

For the writer: start at `materials/2026-11-17_v1/INDEX.md`, then `NVDA/START_HERE.md`. A number is
usable only if it appears in `facts.jsonl`; a sentence is usable only if every figure in it traces
to an evidence id; `assumption` and `scenario_output` are the team's numbers, not the company's.

For the recording, the three points worth making:

1. **Every number has an ID** - `facts.jsonl` carries `NVDA-SEC-FY2026-REV`, `evidence.jsonl`
   resolves it to an SEC accession URL.
2. **The code computes, the model explains** - V3 re-derives every ratio from raw evidence.
3. **It caught the model inventing a price target** - V6 rejected a dollar figure that could not
   be derived, and the model rewrote the sentence. That is the strongest 30 seconds.

Remaining, in order: report text, recording, then optional guidance extraction.
