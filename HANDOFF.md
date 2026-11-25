# Handoff

> Read `README.md` first for how the pipeline works. This page is only about what exists
> and what does not.

---

## Done

**Scope**
- Companies selected from the released list: **NVDA + MSFT**
- Both run end to end and produce a frozen materials bundle under `materials/2026-11-17_v1/`
- The legacy A4 report still works (`--legacy-report --pdf`); no sample PDFs are committed

**Materials contract** (`live/materials.py`, `live/pipeline.py`)
- `facts.jsonl` (typed, cited), `claims.jsonl` (atomic, flagged when uncited), `metrics.csv`,
  `excerpts.md`, `forward.json`, `evidence.jsonl`, `run/` traces, `INDEX.md`, `START_HERE.md`
- frozen per version; a re-run needs `--version`, it never overwrites a bundle

**Data layer** (`company_research/live/sources.py`)
- SEC EDGAR companyfacts: annual 10-K / 20-F facts with accession URL, filing date and fiscal period
- XBRL tag selection by newest coverage, plus a staleness guard that rejects periods over 550 days older than `as_of`
- Yahoo Finance daily closes for price, 52-week range, volume and 30-day change
- On-disk cache, so a run is reproducible offline
- Point-in-time correctness: only facts filed on or before `as_of` are used

**Tool layer** (`live/tools.py`)
- `get_price`, `get_financials`, `calculate_ratio`
- One envelope `{ok, data, evidence, error}`; tools never raise at the model

**LLM layer** (`live/llm.py`)
- OpenAI-compatible client, provider swap is an `.env` change
- Model chain: `glm-4.7-flash` (thinking disabled) -> `glm-4-flash-250414` -> `glm-z1-flash`
- Handles `<think>` blocks, truncation (`finish_reason=length`), and 429 backoff
- Records `llm.served_by` when a fallback answers

**Analysis and validation** (`live/agents.py`)
- Deterministic metrics in `Decimal`; the model never computes a reported figure
- Pre-computed `derived` block (year-over-year deltas, per-year margins, bps moves) injected into the prompt
- V1-V8: citation existence, evidence existence, ratio recomputation, disclaimer, numeric whitelist, money/percent/bps recomputability, page cap, direction consistency
- One rewrite round on failure, then sentence redaction as a last resort

**Delivery** (`live/report.py`, `live/pdf.py`)
- Eleven-section Markdown note
- A4 PDF via headless Chrome/Edge, page count asserted at 10

**Prompts** (`prompts/`)
- Four files: tool agent, analyst system, output schema, repair instruction
- Index with per-file versions
- `run/prompt_transcript.md` in each bundle: the exact messages a model received

**Repository**
- 15 tests, all green
- Two frozen bundles committed in `materials/`
- Entirely in English
- `.env` is untracked: only `.env.example` is committed

---

## Remaining

**Recording - the only hard deliverable with no progress**
- <=10 minutes, shows a real run, explains the framework and method rather than reading the report

**Report depth** (materials are ready; the writing is not)
- The bundle now carries 10-K Item 1/1A/7 quotes, quarterly figures and scenarios, so the report
  text can be written from `START_HERE.md` without touching code

**Coverage still open**
- Earnings-call transcripts: not implemented, named in every bundle's `missing`
- Peer valuation: out of scope
- Guidance extraction: `forward.json.guidance` is empty until a filing quote is wired

**Optional**
- Tune V8 to reduce false positives on multi-year sentences

---

## How to run it

```bash
pip install -r requirements.txt
python check_api.py                                                    # three [OK] lines
python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf
python run_batch.py --tickers NVDA,MSFT --as-of 2026-11-17 --pdf
```

No quota to spend: add `--mock-llm`. It keeps real data and swaps only the narrative.

Tests without pytest:

```bash
python -c "
import importlib, sys; sys.path.insert(0, '.')
ok = fail = 0
mod = importlib.import_module('tests.test_live_core')
for n in dir(mod):
    if n.startswith('test_'):
        try: getattr(mod, n)(); ok += 1
        except Exception as e: fail += 1; print('FAIL', n, e)
print(ok, 'passed', fail, 'failed')"
```

---

## Traps

**Do not restore the removed parallel pipeline.** `analysis.py`, `metrics.py`, `pipeline.py`,
`report.py`, `sources.py`, `validation.py` at package root, `fixtures/` and `test_prototype.py`
belonged to the deleted `--source fixture` path. One pipeline, one place to look.

**Never pick "the first XBRL tag that has data".** NVDA's old revenue tag stops at FY2022; taking
the first match published a four-year-old year as current with validation fully green. Selection is
by newest coverage, and `STALE` guards the rest.

**No price targets.** The first draft wrote "could reach $400"; V6 blocked it. That is the design.
Scenarios describe conditions, never price levels.

**The page cap is hard.** Ten A4 pages. V7 counts and fails above it.

**Redaction belongs to the legacy path.** On the materials path an uncited claim is flagged
`needs_human_review` instead of being deleted, so a writer can see what the model got wrong.

**The key is not in the repo.** `.env` is untracked; `.env.example` holds placeholders. An earlier
commit did contain a key, so that one must be revoked in the GLM console - deleting the file does
not invalidate it. A second key in `LLM_FALLBACK_API_KEYS` takes over when the first is exhausted.

**PDF needs a browser.** Chrome or Edge headless. Inside a restricted sandbox Chrome cannot start
(it needs named pipes). Without a browser, `--pdf` degrades to a warning and the Markdown is
still written. `glm-4.7-flash` is rate limited at peak; check `served_by`.

---

## Extending

**Another company** - change `--tickers`, but first confirm it files a 10-K or 20-F.
`NO_DATA` means no annual XBRL (A-shares, Korean, Taiwanese and Tokyo listings, or quarterly-only
filers). Supporting Asia needs a new adapter in `live/sources.py` producing the same `Evidence`.

**A new tool** - add the spec to `SPECS` in `live/tools.py`, implement it in `Toolbox` returning
`{ok, data, evidence, error}`, then mention it in `prompts/10_tool_agent.md`.

**Layout** - `live/report.py` owns structure, the `CSS` block in `live/pdf.py` owns the page.
Re-run with `--pdf` and watch the page count.

---

## Before submitting

- [ ] both bundles carry `run/prompt_transcript.md`
- [ ] 15 tests green
- [ ] `git status` shows no `outputs/`, no `cache/`
- [ ] `prompts/` holds all four files, the index and the transcript
- [ ] the recording is <=10 minutes, plays, and shows a real run
- [ ] every command in `README.md` has been typed once
- [ ] both PDFs are at most 10 pages (currently 6 and 5)

---

> The data is real, the arithmetic is ours, the model only explains. If it invents a number,
> the code stops it. What is left is the recording and report depth, not a rewrite.
