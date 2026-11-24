> **Superseded in part (2026-11-25).** The pipeline's primary output is now a frozen materials
> bundle under `materials/`, not a report: see [`docs/MATERIALS_SCHEMA.md`](docs/MATERIALS_SCHEMA.md)
> and run `python -m company_research --ticker NVDA --as-of 2026-11-17`. The requirements and
> the "what the course expects" sections below are still accurate; the "what exists" section
> describes the pre-materials state and the legacy `--legacy-report` path.

# Project brief (read this first, ~900 words)

One-page context for an agent or a new contributor. Everything below is verifiable in this repo
or in the lecture decks cited. Deadline: **2026-11-29 23:59** (course weight 30%).

---

## 1. What the deliverable must be

Source: Lecture 1 slide 6 + Appendix B (slide 35).

| Requirement | Detail |
|---|---|
| Team | 2-3 people |
| Scope | multi-step LLM agent doing equity research on **2-3 companies** from a teacher-released list |
| Data named in the brief | Yahoo Finance price/volume, SEC EDGAR filings (10-K/**10-Q**), earnings-call transcripts, SeekingAlpha |
| Method | orchestrate the LLM with **tool / function calling** |
| Analysis | each company's **recent and forward-looking** trajectory |
| Deliverable 1 | source code + prompts |
| Deliverable 2 | **one report per company, <=10 A4 pages** |
| Deliverable 3 | **<=10 minute recording**: framework and method, not a reading of the report |
| Grading | accuracy / coverage / citation (Appendix B, "you will practice") — **no rubric was published** |

Companies chosen: **NVDA + MSFT** (both file a 10-K; they sit at the two ends of the same AI
capex cycle - NVDA sells compute, MSFT spends 34.9% of revenue buying it).

## 2. What the course says the agent should look like

Lecture 6 (NLP/LLMs) is the technical reference for this project. It names four building blocks
and says the project is where you assemble them:

1. **Prompt engineering**: system prompt, few-shot, chain-of-thought, structured output,
   hallucination control (5 defences: require citations, force "I don't know", recompute ratios in
   code, temperature 0, ground in fetched data).
2. **Tool calling**: the model names the tool and arguments; **your code executes it**.
3. **RAG**: explicitly marked *optional* for this project.
4. **Agents**: perceive-think-act-observe loop; multi-agent split Data -> Analysis -> Writer
   (Reviewer optional). FinRobot/DojoAgents are reference architectures, not dependencies.

Lecture 10 adds the course's own extension guidance: the project is "a miniature Quant 3.0
system - extend it by adding Layer 2 (a math layer), a self-reflection loop, memory, and
multi-agent split"; hybrid = LLM layer + math layer + human-in-the-loop; and the core commandment
"don't let LLMs directly predict prices".

## 3. What exists in this repo

A working pipeline, 1,845 LOC Python across 14 files, 35 tracked files, 7 tests green.

```
ticker
  -> Stage A  model calls get_price / get_financials / calculate_ratio (real function calling)
  -> Stage B  SEC EDGAR companyfacts (10-K/20-F XBRL) + Yahoo daily closes
              every figure becomes an Evidence record: url, fiscal period, filed date, excerpt
  -> Stage C  code computes 9 metrics in Decimal (growth, 4 margins, capex intensity, FCF,
              market cap, P/E) - the model never computes a reported figure
  -> Stage D  one JSON-mode call over a DATA block that includes a pre-computed `derived`
              section (yoy deltas, per-year margins, bps moves); prose must carry [evidence-id]
  -> Stage E  V1-V8 validation; on failure one rewrite, then unsupported sentences are deleted
  -> Stage F  Markdown -> A4 PDF via headless Chrome, page count asserted <=10 (V7)
```

Validation layers: V1 citation exists, V2 metric evidence exists, V3 ratios recomputed from raw
evidence (1e-6), V4 disclaimer, V5 narrative numbers present in data, V6 money/%/bps recomputable,
V7 page cap, V8 claim direction matches the computed change.

Model: free `glm-4.7-flash` with `thinking: disabled` (~55-70 s per company), fallback chain
`glm-4-flash-250414` -> `glm-z1-flash`; `manifest.llm.served_by` records who actually answered.

Files: `prompts/` (4 prompts + index + a transcript of one real request), `company_research/`
(`models.py` contract, `cli.py`, `live/{sources,tools,llm,agents,report,pdf}.py`),
`facts/` (fact sheet per company for the writer), `examples/` (the two committed reports),
`TEAM.md` (who owns what), `HANDOFF.md` (status), `RECORDING.md` (video plan).

## 4. Compliance

| Requirement | Status |
|---|---|
| 2-3 companies from the list | done (NVDA, MSFT) |
| multi-step agent + tool calling | done |
| Yahoo prices + SEC 10-K | done |
| SEC 10-Q | **missing** |
| earnings-call transcripts | **missing** |
| 10-K narrative (Business / Risk Factors / MD&A) | **missing** - so report sections 2 and 8 say "data unavailable" |
| recent + forward-looking | partial: recent is solid; forward is qualitative only |
| code + prompts | done |
| report <=10 A4 pages | done (NVDA 5, MSFT 6) |
| recording | **not started** (owned by another teammate) |

## 5. Known technical debt

- `pe_ttm` is actually market cap / latest fiscal-year net income, not TTM. Rename to `pe_fy` or
  compute a real TTM once quarterly data exists.
- Prompts and `report.py` both **hardcode** "no quarterly data, no transcripts"; adding collectors
  without changing those two places leaves the feature invisible.
- V6's numeric whitelist rejects forecast values; scenarios need a separate typed field
  (`assumption` / `scenario_output`) rather than loosening factual validation.
- Evidence IDs embed the price date (`NVDA-YF-20261117-CLOSE`); re-running with a new `as_of`
  invalidates every ID a writer has already cited. Freeze a run before hand-off.

## 6. Highest-value work remaining (ranked)

1. **10-K sections** (Item 1 Business, Item 1A Risk Factors, Item 7 MD&A) as citable excerpts.
   Only real lever on coverage; sections 2 and 8 are empty without it. Also fixes "why did margin
   move", which the numbers cannot explain.
2. **Typed fact sheet** - label every fact `reported | derived | guidance | assumption |
   scenario_output`, then let scenarios use assumption numbers under formula validation only.
3. **Quarterly data** (10-Q): last 4 single quarters + prior-year comparatives, YTD kept separate;
   also enables a real TTM P/E.
4. **Update prompt + report templates** so narrative sections stop declaring themselves unavailable.
5. Transcripts last; if unavailable, say so explicitly in the report - that is acceptable.

Do **not**: add RAG/vector store (optional per the lecture), add more validators, support Asian
listings, build a UI, or chase a peer-comparison table.

## 7. Traps that have already bitten

- XBRL tag generation changes over time: taking "the first tag with data" published a four-year-old
  fiscal year as current, with validation fully green. Selection is by newest coverage + a
  staleness guard (550 days).
- Reasoning models spend the token budget thinking and return empty content; `thinking: disabled`
  fixed it (3.4k -> 0 reasoning chars, 9.1s -> 2.4s on the same task).
- Models invent price targets and misstate direction ("margins expanded" while they fell 392 bps);
  V6 and V8 exist because of that.
- Chrome cannot launch inside a restricted sandbox (needs named pipes); `--pdf` degrades to a
  warning and the Markdown is still written.
