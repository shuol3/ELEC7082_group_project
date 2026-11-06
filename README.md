# ELEC7082 LLM Research Agent — prototype

Two modes share one contract (`Evidence` / `Metric`), so the validation and report
structure is identical whether data is fake or real.

**中文说明见 [README_zh.md](README_zh.md)** —— 给队友的完整上手文档（安装、原理、边界、改进路线）。

| Mode | Command | Data | LLM |
|---|---|---|---|
| `fixture` | `python -m company_research --ticker DEMO --as-of 2024-12-31` | local JSON | none |
| `live` | `python -m company_research --ticker AAPL --as-of 2026-11-05 --source live` | SEC EDGAR + Yahoo Finance | OpenAI-compatible API |

Sample output without running anything: [`examples/AAPL_2026-11-05_report.md`](examples/AAPL_2026-11-05_report.md).

## Live mode setup

```bash
pip install -r requirements.txt
cp .env.example .env        # then fill LLM_API_KEY (and pick a provider)
python check_api.py         # verifies key + tool calling + JSON mode
python -m company_research --ticker AAPL --as-of 2026-11-05 --source live
```

Batch:

```bash
python run_batch.py --tickers AAPL,MSFT,NVDA --as-of 2026-11-05
```

No key yet? Still demoable:

```bash
python -m company_research --ticker AAPL --as-of 2026-11-05 --source live --mock-llm
```

`--mock-llm` keeps the real data pipeline and swaps only the narrative for a
deterministic template — the numbers, citations and validation are unchanged.

## What one run does

1. **Tool-calling stage** — the model is given `get_price`, `get_financials`,
   `calculate_ratio` and decides itself what to call (real function calling).
   If it under-calls, code fills the gap; the run manifest records both.
2. **Pull data** — Yahoo Finance daily closes (point-in-time: only rows `<= as_of`)
   and SEC XBRL annual facts (only filings `filed <= as_of`).
3. **Compute ratios in code** — the model never computes a reported figure.
4. **Structured analysis** — one JSON-mode call returns a fixed schema; every
   sentence carries `[evidence-id]` citations.
5. **Validate** — V1 citations exist, V2 metric evidence exists, V3 every metric
   recomputes from the evidence register, V4 disclaimer present, V5 narrative
   numbers must appear in the data block. Failure blocks the output.
6. **Render** — Markdown note + JSON payload + run manifest in `outputs/<run_id>/`.

## Layout

```
company_research/
├── models.py            # shared Evidence / Metric / Snapshot contract (unchanged)
├── metrics.py           # deterministic ratios for fixture mode
├── validation.py        # validation for fixture mode
├── report.py            # renderer for fixture mode
├── live/
│   ├── sources.py       # SEC EDGAR + Yahoo Finance (the only network layer)
│   ├── tools.py         # tool specs + execution, unified envelope
│   ├── llm.py           # OpenAI-compatible client, retries, JSON parsing
│   ├── agents.py        # Data -> Analysis -> Writer + validation
│   ├── report.py        # 10-section research note
│   └── prompts/         # system_analyst.md, tool_agent.md
└── cli.py               # --source fixture|live, --mock-llm

check_api.py             # 30-second capability probe
run_batch.py             # run several tickers, print a summary table
examples/                # a real generated report, for readers without a key
```

## Test

```bash
python -m pytest
```

8 tests: 3 offline end-to-end on the fixture, 5 for the live core — metric maths,
unknown-citation blocking, tampered-metric blocking, fabricated-price-target blocking,
and a positive case proving real figures still pass.

## Self-correction

A failed validation is not a dead end:

1. the errors are fed back to the model with the rejected JSON and it is asked to rewrite (1 retry);
2. if it still fails, any sentence containing a figure the data cannot support is **deleted**
   and the count is reported in the validation warnings and the run manifest.

The pipeline never ships a number it cannot trace.

## Known gaps (next sprint)

- Single company per run; no peer comparison.
- Annual 10-K facts only — no quarterly, no transcripts, no 10-K narrative text.
- Report is Markdown, not yet paginated to the 10-page A4 budget.
- No caching layer for LLM responses, so re-runs are not yet byte-identical.
