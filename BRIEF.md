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

A working pipeline, ~2,300 LOC Python, 15 tests green, two frozen bundles in
`materials/2026-11-17_v1/`.

```
ticker
  -> model calls get_price / get_financials (real function calling; the trace is committed)
  -> SEC EDGAR XBRL (10-K annual, 10-Q quarterly) + the 10-K's own narrative + Yahoo prices
  -> every figure becomes an Evidence record: url, period, filed date, excerpt
  -> code computes annual ratios, single quarters, YTD, TTM in Decimal
  -> one JSON-mode call: the model writes atomic claims and scenario assumptions only
  -> V1-V8 validation; one real repair round on failure, with the trace committed
  -> frozen bundle: facts.jsonl, claims.jsonl, metrics.csv, excerpts.md, forward.json,
     evidence.jsonl, run/{manifest, tool_trace, prompt_transcript, validation, repair_trace}
```

Validation: V1 citation exists, V2 metric evidence exists, V3 ratios recomputed from raw evidence
(1e-6), V4 disclaimer, V5 narrative numbers present in data, V6 money/%/bps recomputable, V7 page
cap (legacy PDF path only), V8 claim direction matches the computed change.

Model: free `glm-4.7-flash` with `thinking: disabled`, model fallback chain
`glm-4-flash-250414` -> `glm-z1-flash`, and a second API key that takes over when the first is
dead or out of quota. The manifest records a hash of whichever key served.

## 4. Compliance

| Requirement | Status |
|---|---|
| 2-3 companies from the list | done (NVDA, MSFT) |
| multi-step agent + tool calling | done, trace committed per bundle |
| Yahoo prices + SEC 10-K | done |
| SEC 10-Q | done (single quarters, YTD, derived Q4, TTM) |
| 10-K narrative (Item 1 / 1A / 7) | done (9 quoted excerpts per company) |
| recent + forward-looking | recent: quarterly series; forward: catalyst + assumption + code-computed scenarios, no price target |
| code + prompts | done |
| report <=10 A4 pages | the writing is a teammate's task; the legacy renderer asserts the cap |
| recording | not started (another teammate) |
| earnings-call transcripts | **missing**, named in every bundle |

## 5. Known technical debt

- `forward.json.guidance` is empty: no guidance extraction from filings yet.
- Scenario assumptions fall back to a fixed table when the model omits them.
- The legacy report path (`--legacy-report`) is kept for the recording and is not developed.
- Evidence ids embed the price date, so a re-run with a new `as_of` invalidates old citations.
  A frozen bundle is therefore never overwritten.

## 6. Highest-value work remaining (ranked)

1. Guidance extraction: pull forward-looking statements from 10-K Item 7 into `forward.json`.
2. Anchor scenarios on the observed trend instead of the default table.
3. Transcripts, last: no reliable free source, and saying so in `missing` is honest.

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
