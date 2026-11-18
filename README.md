# ELEC7082 — LLM Equity Research Agent

An LLM agent that produces a validated, citation-backed equity research note for a US-listed
company, in about 30 seconds, from live SEC filings and market data.

**中文文档：[README_zh.md](README_zh.md)** · **交接说明：[HANDOFF.md](HANDOFF.md)**

```
ticker ──▶ tool-calling agent ──▶ SEC EDGAR + Yahoo ──▶ code computes ratios
        ──▶ LLM structured analysis ──▶ six-layer validation ──▶ Markdown + A4 PDF
```

## Why it is different from "ask GPT to write a report"

| Risk | How it is handled |
|---|---|
| Model invents numbers | Every figure must trace to an `Evidence` record with URL, period and filing date |
| Model miscites | V1/V2 check every `[ID]` exists; V3 recomputes ratios from raw evidence |
| Model fabricates price targets | V6 rejects any `$` or `%` figure outside the data range |
| Stale filings presented as current | Latest-period guard rejects data older than 550 days than `as_of` |
| Report too long to submit | A4 PDF export asserts the 10-page cap (V7) |

A failed validation is fed back to the model for one rewrite; if it still fails, the offending
sentences are deleted and the count is reported. The pipeline never ships an untraceable number.

## Quick start

```bash
pip install -r requirements.txt
python check_api.py           # verifies key (already in .env) + tool calling + JSON mode
python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf
```

> **API key**: `.env` is committed on purpose. The account holds no balance, only free
> quota, so sharing the key is cheaper than making everyone register. Rotate it in the
> provider console if it gets abused; no code change needed.

Output: `outputs/<ticker>/` with `_report.md`, `_report.pdf` and `_research.json`.

Batch:

```bash
python run_batch.py --tickers NVDA,MSFT --as-of 2026-11-17 --pdf
```

No API key? `--mock-llm` keeps the real data pipeline and swaps only the narrative.

## Layout

```
prompts/                  the four prompts (the graded artefact)
  ├── 10_tool_agent.md
  ├── 20_analyst_system.md
  └── README.md           index, versions, design rules
company_research/
  ├── models.py           Evidence / Metric contract
  ├── cli.py              entry point
  └── live/
      ├── sources.py      SEC EDGAR + Yahoo (only network layer)
      ├── tools.py        three tools + unified envelope
      ├── llm.py          OpenAI-compatible client
      ├── agents.py       orchestration + V1–V8 + repair/redact
      ├── report.py       11-section Markdown note
      └── pdf.py          A4 rendering + page assertion
tests/                    8 tests
examples/                 two real generated reports (PDF + MD)
check_api.py              30-second capability probe
run_batch.py              multi-company runner
```

## Tests

```bash
python -m pytest          # or: python -c "import tests..." (no pytest installed)
```

8 tests: metric maths, unknown-citation blocking, tampered-metric blocking, fabricated
price-target blocking, and a positive case proving legitimate figures still pass.

## Status

Course project, deadline 2026-11-29. Working prototype; not a complete deliverable — see
[HANDOFF.md](HANDOFF.md) for what remains.
