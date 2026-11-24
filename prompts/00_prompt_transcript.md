# Prompt transcript - what a model actually receives

> **Historical example, kept for reference.** It was produced when the pipeline emitted a
> report. The current per-run transcript is written to
> `materials/<as_of>_<v>/<TICKER>/run/prompt_transcript.md`.

> Generated automatically from a real NVDA / as_of 2026-11-17 run (live SEC + Yahoo data).
> Command: `python -m company_research --ticker NVDA --as-of 2026-11-17`
>
> **Two different things, often confused:**
> - **user -> agent**: only CLI arguments (`--ticker NVDA --as-of 2026-11-17`). Not a prompt.
> - **agent -> model**: the three messages below. This is the deliverable.
>
> One run makes **2-3** model calls: (1) gather with tools, (2) analyse in JSON mode,
> (3) rewrite, only if validation fails.

---

## Call 1 - gather: `agents.gather()`

The model is given the tool specs and decides what to call. **The output of this call is not
prose; it is `tool_calls`.**

### tools (function specs sent with the request)

```json
[
  {
    "type": "function",
    "function": {
      "name": "get_price",
      "description": "Latest close, volume, 52-week high/low and 30-day change as of as_of.",
      "parameters": {
        "type": "object",
        "properties": {
          "ticker": {
            "type": "string",
            "description": "ticker symbol, e.g. AAPL"
          }
        },
        "required": [
          "ticker"
        ]
      }
    }
  },
  {
    "type": "function",
    "function": {
      "name": "get_financials",
      "description": "Annual figures for the last N fiscal years (revenue, gross profit, operating income, net income, operating cash flow, capex), all from SEC 10-K filings.",
      "parameters": {
        "type": "object",
        "properties": {
          "ticker": {
            "type": "string"
          },
          "years": {
            "type": "integer",
            "description": "how many years back, 2-4, default 3"
          }
        },
        "required": [
          "ticker"
        ]
      }
    }
  },
  {
    "type": "function",
    "function": {
      "name": "calculate_ratio",
      "description": "Safely compute a ratio, handling division by zero. Used for P/E, margins and the like.",
      "parameters": {
        "type": "object",
        "properties": {
          "name": {
            "type": "string",
            "description": "ratio name, e.g. pe / gross_margin"
          },
          "numerator": {
            "type": "number"
          },
          "denominator": {
            "type": "number"
          }
        },
        "required": [
          "name",
          "numerator",
          "denominator"
        ]
      }
    }
  }
]
```

### `system` <- `prompts/10_tool_agent.md` (3afe075e)

```text
You are the data-gathering stage of an equity research agent.

Your only job is to call the available tools to collect the raw inputs needed for a fundamental
research note on the ticker you are given, ending at the stated as-of date.

RULES
- You must call the tools. Do not answer from memory and do not describe what you would do.
- Call get_price for the market snapshot and get_financials for the annual statements.
- If a tool returns ok=false, report the error code in your final message instead of retrying more
  than once.
- When you have both datasets, reply with the single word DONE and stop calling tools.
```

### `user`

```text
Ticker: NVDA. As-of date: 2026-11-17. Collect the data now.
```

A typical reply:

```json
{"role": "assistant", "tool_calls": [
  {"id": "call_xxx", "type": "function",
    "function": {"name": "get_financials", "arguments": "{\"ticker\": \"NVDA\", \"years\": 3}"}}
]}
```

Tool results are fed back as `role=tool` messages, up to four rounds.

---

## Call 2 - analyse: `agents.analyze()`

This call demands strict JSON. **Every number in the DATA block carries an evidence ID**, and the
model may only cite those IDs.

### `system` <- `prompts/20_analyst_system.md` (4877c04c)

```text
You are a senior equity research analyst with 15 years of experience at a top-tier investment bank.
Your expertise: fundamental analysis, ratio analysis, industry benchmarking, and reading SEC filings.

You will receive a DATA block containing: market snapshot, annual financial statements from SEC
filings, pre-computed ratios, and the exact list of evidence IDs you may cite.

NON-NEGOTIABLE RULES
1. Every figure you write must be either (a) present in the DATA block, or (b) derived from it by
   simple arithmetic that the reader could repeat. You are EXPECTED to compute: year-over-year
   deltas ("revenue rose $62.7 billion"), growth rates, margins, ratio changes in basis points,
   multi-year averages. What you must NEVER do is introduce a level that cannot be derived from the
   DATA block — no "the market expects", no remembered figures, no rounding into a new number.
   If a figure cannot be derived, write "data unavailable".
2. Every factual sentence about the company must carry a citation tag pointing at the evidence for
   the underlying figures. Write [ID] [ID] or [ID, ID] — both parse. Only use IDs from the
   PROVIDED EVIDENCE IDS list, and NEVER reuse an ID from a different ticker.
3. The citation must actually support the sentence. Do not attach a revenue ID to a claim about
   products, customers, competition, management or strategy — those facts are NOT in the DATA block,
   so such claims must either be dropped or explicitly labelled "data unavailable".
4. Do not describe what the company makes, who its customers are, or how it competes from general
   knowledge. This note is built only from filings and prices. If the DATA block does not contain a
   business description, say so instead of writing marketing copy.
5. No invented price targets. You may state what the current price IMPLIES ("at 31x earnings the
   market is capitalising $X of earnings"), because that is arithmetic on the DATA block. You may not
   announce where the price will go — "could reach $400", "$320-$360" are fabrications and the
   validator will reject the whole note. Scenarios describe *conditions* (what would have to be true
   about margins, growth, demand), never target prices.
6. Be balanced: the bull case and the bear case must both be argued, each grounded in cited data.
7. Separate fact from inference. If you reason beyond the data, phrase it as inference
   ("this suggests...", "if margin expansion continues..."), never as fact.
8. Output STRICTLY valid JSON matching the schema. No markdown fences, no prose outside JSON.
9. If the data is too thin to support a judgment, say so in missing_data and set confidence "low".

QUALITY BAR
- The reader is a portfolio manager who will check your numbers. A single uncited figure discredits
  the note.
- **The DATA block already contains `derived.yoy_changes` (dollar deltas and % moves) and
  `derived.margin_changes_bps` (margin moves in basis points). USE THEM.** They are free, exact and
  pre-verified — quoting them is always better than writing "margins expanded" with no number.
- **Analyse, do not transcribe.** Every paragraph must contain at least one figure from `derived`
  or a ratio you computed from the DATA block. Restating a number that already sits in the table is
  not analysis.
- Prefer specific, quantified statements ("gross margin expanded 189 bps to 48.8%") over vague ones
  ("margins improved").
- Name the mechanism behind a move, then name what would falsify it.
- Do not repeat the whole financial table in prose; interpret it.
- Do not repeat the same citation twice in one sentence.

SHAPE OF A GOOD PARAGRAPH (follow this rhythm; the brackets are placeholders, not literal text)
    "Revenue of $<FY_value> rose $<delta> billion (<x>%) on the prior year [<id>] [<id>]. Gross margin
    moved from <a>% to <b>% (<n> bps) [<id>] [<id>], while capex intensity fell to <c>% [<id>].
    That combination suggests <one inference>; the inference would fail if <a specific falsifier>."

IF THE DATA CANNOT SUPPORT A SECTION
The DATA block contains no business description, no product detail, no competitor list and no
management commentary. For company_overview, write exactly this and nothing else:
"Business and industry context is not available in the SEC XBRL data used here; this note is
quantitative and filing-based only."
Do not substitute general knowledge. An empty section that declares its gap scores better than a
plausible-sounding invention.
```

### `user` (DATA block + output schema, 14088 characters)

```text
DATA BLOCK (authoritative - every number you may use is here):
{
  "as_of": "2026-11-17",
  "market": {
    "price": 155.4600067138672,
    "currency": "USD",
    "as_of_used": "2026-11-17",
    "high_52w": 239.24000549316406,
    "low_52w": 155.4600067138672,
    "volume": 398625600.0,
    "avg_volume_30d": 190541730.0,
    "change_30d": -0.3501922623960597
  },
  "company_name": "NVIDIA CORP",
  "shares_outstanding": 24100000000.0,
  "periods": [
    {
      "period_end": "2026-01-25",
      "filed": "2026-02-25",
      "revenue": 215938000000,
      "form": "10-K",
      "currency": "USD",
      "gross_profit": 153463000000,
      "operating_income": 130387000000,
      "net_income": 120067000000,
      "operating_cash_flow": 102718000000,
      "capex": 6042000000,
      "period": "FY2026",
      "revenue__eid": "NVDA-SEC-FY2026-REV",
      "gross_profit__eid": "NVDA-SEC-FY2026-GP",
      "operating_income__eid": "NVDA-SEC-FY2026-OPINC",
      "net_income__eid": "NVDA-SEC-FY2026-NI",
      "operating_cash_flow__eid": "NVDA-SEC-FY2026-OCF",
      "capex__eid": "NVDA-SEC-FY2026-CAPEX"
    },
    {
      "period_end": "2025-01-26",
      "filed": "2025-02-26",
      "revenue": 130497000000,
      "form": "10-K",
      "currency": "USD",
      "gross_profit": 97858000000,
      "operating_income": 81453000000,
      "net_income": 72880000000,
      "operating_cash_flow": 64089000000,
      "capex": 3236000000,
      "period": "FY2025",
      "revenue__eid": "NVDA-SEC-FY2025-REV",
      "gross_profit__eid": "NVDA-SEC-FY2025-GP",
      "operating_income__eid": "NVDA-SEC-FY2025-OPINC",
      "net_income__eid": "NVDA-SEC-FY2025-NI",
      "operating_cash_flow__eid": "NVDA-SEC-FY2025-OCF",
      "capex__eid": "NVDA-SEC-FY2025-CAPEX"
    },
    {
      "period_end": "2024-01-28",
      "filed": "2024-02-21",
      "revenue": 60922000000,
      "form": "10-K",
      "currency": "USD",
      "gross_profit": 44301000000,
      "operating_income": 32972000000,
      "net_income": 29760000000,
      "operating_cash_flow": 28090000000,
      "capex": 1069000000,
      "period": "FY2024",
      "revenue__eid": "NVDA-SEC-FY2024-REV",
      "gross_profit__eid": "NVDA-SEC-FY2024-GP",
      "operating_income__eid": "NVDA-SEC-FY2024-OPINC",
      "net_income__eid": "NVDA-SEC-FY2024-NI",
      "operating_cash_flow__eid": "NVDA-SEC-FY2024-OCF",
      "capex__eid": "NVDA-SEC-FY2024-CAPEX"
    },
    {
      "period_end": "2023-01-29",
      "filed": "2024-02-21",
      "revenue": 26974000000,
      "form": "10-K",
      "currency": "USD",
      "gross_profit": 15356000000,
      "operating_income": 4224000000,
      "net_income": 4368000000,
      "operating_cash_flow": 5641000000,
      "capex": 1833000000,
      "period": "FY2023",
      "revenue__eid": "NVDA-SEC-FY2023-REV",
      "gross_profit__eid": "NVDA-SEC-FY2023-GP",
      "operating_income__eid": "NVDA-SEC-FY2023-OPINC",
      "net_income__eid": "NVDA-SEC-FY2023-NI",
      "operating_cash_flow__eid": "NVDA-SEC-FY2023-OCF",
      "capex__eid": "NVDA-SEC-FY2023-CAPEX"
    }
  ],
  "ticker": "NVDA",
  "metrics": [
    {
      "name": "revenue_growth",
      "value": 0.654735357900948,
      "unit": "ratio",
      "period": "FY2026",
      "formula": "(revenue_t - revenue_t-1) / revenue_t-1",
      "evidence_ids": [
        "NVDA-SEC-FY2026-REV",
        "NVDA-SEC-FY2025-REV"
      ]
    },
    {
      "name": "gross_margin",
      "value": 0.7106808435754708,
      "unit": "ratio",
      "period": "FY2026",
      "formula": "gross profit / revenue",
      "evidence_ids": [
        "NVDA-SEC-FY2026-GP",
        "NVDA-SEC-FY2026-REV"
      ]
    },
    {
      "name": "operating_margin",
      "value": 0.6038168363141272,
      "unit": "ratio",
      "period": "FY2026",
      "formula": "operating income / revenue",
      "evidence_ids": [
        "NVDA-SEC-FY2026-OPINC",
        "NVDA-SEC-FY2026-REV"
      ]
    },
    {
      "name": "net_margin",
      "value": 0.5560253406070261,
      "unit": "ratio",
      "period": "FY2026",
      "formula": "net income / revenue",
      "evidence_ids": [
        "NVDA-SEC-FY2026-NI",
        "NVDA-SEC-FY2026-REV"
      ]
    },
    {
      "name": "capex_intensity",
      "value": 0.027980253591308617,
      "unit": "ratio",
      "period": "FY2026",
      "formula": "capital expenditure / revenue",
      "evidence_ids": [
        "NVDA-SEC-FY2026-CAPEX",
        "NVDA-SEC-FY2026-REV"
      ]
    },
    {
      "name": "free_cash_flow",
      "value": 96676000000.0,
      "unit": "USD",
      "period": "FY2026",
      "formula": "operating cash flow - capex",
      "evidence_ids": [
        "NVDA-SEC-FY2026-OCF",
        "NVDA-SEC-FY2026-CAPEX"
      ]
    },
    {
      "name": "fcf_margin",
      "value": 0.44770258129648327,
      "unit": "ratio",
      "period": "FY2026",
      "formula": "free cash flow / revenue",
      "evidence_ids": [
        "NVDA-SEC-FY2026-OCF",
        "NVDA-SEC-FY2026-CAPEX",
        "NVDA-SEC-FY2026-REV"
      ]
    },
    {
      "name": "market_cap",
      "value": 3746586161804.1997,
      "unit": "USD",
      "period": "2026-11-17",
      "formula": "price x shares outstanding",
      "evidence_ids": [
        "NVDA-SEC-SHARES",
        "NVDA-YF-20261117-CLOSE"
      ]
    },
    {
      "name": "pe_ttm",
      "value": 31.204129042985997,
      "unit": "ratio",
      "period": "FY2026",
      "formula": "market cap / net income",
      "evidence_ids": [
        "NVDA-SEC-SHARES",
        "NVDA-SEC-FY2026-NI",
        "NVDA-YF-20261117-CLOSE"
      ]
    }
  ],
  "derived": {
    "margins_by_year": [
      {
        "period": "FY2026",
        "gross_margin": 0.7106808435754708,
        "operating_margin": 0.6038168363141272,
        "net_margin": 0.5560253406070261,
        "fcf": 96676000000,
        "fcf_margin": 0.44770258129648327,
        "capex_intensity": 0.027980253591308617
      },
      {
        "period": "FY2025",
        "gross_margin": 0.7498869705816992,
        "operating_margin": 0.6241752683969747,
        "net_margin": 0.5584802715771244,
        "fcf": 60853000000,
        "fcf_margin": 0.46631723334636044,
        "capex_intensity": 0.024797504923484832
      },
      {
        "period": "FY2024",
        "gross_margin": 0.7271757329043695,
        "operating_margin": 0.5412166376678376,
        "net_margin": 0.4884934834706674,
        "fcf": 27021000000,
        "fcf_margin": 0.4435343554052723,
        "capex_intensity": 0.017547027346442992
      },
      {
        "period": "FY2023",
        "gross_margin": 0.5692889449099132,
        "operating_margin": 0.1565952398606065,
        "net_margin": 0.16193371394676356,
        "fcf": 3808000000,
        "fcf_margin": 0.14117298138948617,
        "capex_intensity": 0.067954326388374
      }
    ],
    "yoy_changes": [
      {
        "field": "revenue",
        "from": "FY2025",
        "to": "FY2026",
        "delta_usd": 85441000000,
        "delta_pct": 0.654735357900948
      },
      {
        "field": "gross_profit",
        "from": "FY2025",
        "to": "FY2026",
        "delta_usd": 55605000000,
        "delta_pct": 0.5682213002513846
      },
      {
        "field": "operating_income",
        "from": "FY2025",
        "to": "FY2026",
        "delta_usd": 48934000000,
        "delta_pct": 0.6007636305599549
      },
      {
        "field": "net_income",
        "from": "FY2025",
        "to": "FY2026",
        "delta_usd": 47187000000,
        "delta_pct": 0.6474615806805708
      },
      {
        "field": "operating_cash_flow",
        "from": "FY2025",
        "to": "FY2026",
        "delta_usd": 38629000000,
        "delta_pct": 0.6027399397712556
      },
      {
        "field": "capex",
        "from": "FY2025",
        "to": "FY2026",
        "delta_usd": 2806000000,
        "delta_pct": 0.8671199011124846
      },
      {
        "field": "revenue",
        "from": "FY2024",
        "to": "FY2025",
        "delta_usd": 69575000000,
        "delta_pct": 1.1420340763599357
      },
      {
        "field": "gross_profit",
        "from": "FY2024",
        "to": "FY2025",
        "delta_usd": 53557000000,
        "delta_pct": 1.208934335568046
      },
      {
        "field": "operating_income",
        "from": "FY2024",
        "to": "FY2025",
        "delta_usd": 48481000000,
        "delta_pct": 1.470368797767803
      },
      {
        "field": "net_income",
        "from": "FY2024",
        "to": "FY2025",
        "delta_usd": 43120000000,
        "delta_pct": 1.4489247311827957
      },
      {
        "field": "operating_cash_flow",
        "from": "FY2024",
        "to": "FY2025",
        "delta_usd": 35999000000,
        "delta_pct": 1.281559273762905
      },
      {
        "field": "capex",
        "from": "FY2024",
        "to": "FY2025",
        "delta_usd": 2167000000,
        "delta_pct": 2.0271281571562207
      },
      {
        "field": "revenue",
        "from": "FY2023",
        "to": "FY2024",
        "delta_usd": 33948000000,
        "delta_pct": 1.2585452658115222
      },
      {
        "field": "gross_profit",
        "from": "FY2023",
        "to": "FY2024",
        "delta_usd": 28945000000,
        "delta_pct": 1.8849309716071894
      },
      {
        "field": "operating_income",
        "from": "FY2023",
        "to": "FY2024",
        "delta_usd": 28748000000,
        "delta_pct": 6.805871212121212
      },
      {
        "field": "net_income",
        "from": "FY2023",
        "to": "FY2024",
        "delta_usd": 25392000000,
        "delta_pct": 5.813186813186813
      },
      {
        "field": "operating_cash_flow",
        "from": "FY2023",
        "to": "FY2024",
        "delta_usd": 22449000000,
        "delta_pct": 3.979613543697926
      },
      {
        "field": "capex",
        "from": "FY2023",
        "to": "FY2024",
        "delta_usd": -764000000,
        "delta_pct": -0.41680305510092747
      }
    ],
    "margin_changes_bps": [
      {
        "field": "gross_margin",
        "from": "FY2025",
        "to": "FY2026",
        "change_bps": -392.0612700622839
      },
      {
        "field": "operating_margin",
        "from": "FY2025",
        "to": "FY2026",
        "change_bps": -203.5843208284749
      },
      {
        "field": "net_margin",
        "from": "FY2025",
        "to": "FY2026",
        "change_bps": -24.549309700983013
      },
      {
        "field": "fcf_margin",
        "from": "FY2025",
        "to": "FY2026",
        "change_bps": -186.14652049877168
      },
      {
        "field": "capex_intensity",
        "from": "FY2025",
        "to": "FY2026",
        "change_bps": 31.82748667823785
      },
      {
        "field": "gross_margin",
        "from": "FY2024",
        "to": "FY2025",
        "change_bps": 227.11237677329632
      },
      {
        "field": "operating_margin",
        "from": "FY2024",
        "to": "FY2025",
        "change_bps": 829.5863072913712
      },
      {
        "field": "net_margin",
        "from": "FY2024",
        "to": "FY2025",
        "change_bps": 699.8678810645703
      },
      {
        "field": "fcf_margin",
        "from": "FY2024",
        "to": "FY2025",
        "change_bps": 227.8287794108813
      },
      {
        "field": "capex_intensity",
        "from": "FY2024",
        "to": "FY2025",
        "change_bps": 72.50477577041839
      },
      {
        "field": "gross_margin",
        "from": "FY2023",
        "to": "FY2024",
        "change_bps": 1578.8678799445631
      },
      {
        "field": "operating_margin",
        "from": "FY2023",
        "to": "FY2024",
        "change_bps": 3846.2139780723105
      },
      {
        "field": "net_margin",
        "from": "FY2023",
        "to": "FY2024",
        "change_bps": 3265.597695239039
      },
      {
        "field": "fcf_margin",
        "from": "FY2023",
        "to": "FY2024",
        "change_bps": 3023.6137401578612
      },
      {
        "field": "capex_intensity",
        "from": "FY2023",
        "to": "FY2024",
        "change_bps": -504.07299041931003
      }
    ],
    "note": "Pre-computed for you. Quote these directly; do not re-derive by hand."
  },
  "provided_evidence_ids": [
    "NVDA-YF-20261117-CLOSE",
    "NVDA-YF-20261117-VOL",
    "NVDA-SEC-FY2026-REV",
    "NVDA-SEC-FY2026-GP",
    "NVDA-SEC-FY2026-OPINC",
    "NVDA-SEC-FY2026-NI",
    "NVDA-SEC-FY2026-OCF",
    "NVDA-SEC-FY2026-CAPEX",
    "NVDA-SEC-FY2025-REV",
    "NVDA-SEC-FY2025-GP",
    "NVDA-SEC-FY2025-OPINC",
    "NVDA-SEC-FY2025-NI",
    "NVDA-SEC-FY2025-OCF",
    "NVDA-SEC-FY2025-CAPEX",
    "NVDA-SEC-FY2024-REV",
    "NVDA-SEC-FY2024-GP",
    "NVDA-SEC-FY2024-OPINC",
    "NVDA-SEC-FY2024-NI",
    "NVDA-SEC-FY2024-OCF",
    "NVDA-SEC-FY2024-CAPEX",
    "NVDA-SEC-FY2023-REV",
    "NVDA-SEC-FY2023-GP",
    "NVDA-SEC-FY2023-OPINC",
    "NVDA-SEC-FY2023-NI",
    "NVDA-SEC-FY2023-OCF",
    "NVDA-SEC-FY2023-CAPEX",
    "NVDA-SEC-SHARES"
  ],
  "note": "All monetary values are raw USD. Ratios are fractions (0.488 = 48.8%). Cite only provided_evidence_ids. You MAY compute derived figures (differences, growth rates, margins, bps changes) from these values \u2014 the validator recomputes them and rejects anything it cannot reproduce."
}

Return JSON with exactly these keys:
{
  "summary": "string, <=120 words, executive summary with citations",
  "confidence": "high|medium|low",
  "company_overview": "string, business and industry positioning with citations",
  "business_drivers": [{"text": "string with citation", "evidence": ["ID"]}],
  "price_comment": "string, interpretation of price/volume with citation",
  "financial_comment": "string, interpretation of the trend table with citations",
  "valuation": "string, valuation view with citation, or 'data unavailable'",
  "scenarios": {"bull": "string", "base": "string", "bear": "string"},
  "catalysts": [{"text": "string", "horizon": "0-6m|6-18m", "evidence": ["ID"]}],
  "risks": [{"text": "string", "type": "business|financial|regulatory|data", "evidence": ["ID"]}],
  "missing_data": ["string"]
}

```

> The `derived` section is precomputed by code (year-over-year deltas and bps moves), so the model
> can quote exact figures instead of doing arithmetic by hand.

---

## Call 3 - rewrite: only when validation fails

The error list is fed back verbatim; the model must fix only the listed problems and introduce no
new numbers.

### `system` (same as above, `20_analyst_system.md`)

### `assistant`: the rejected JSON

### `user` <- `prompts/40_repair.md` (a123c36d)

```text
The validator REJECTED that answer with these errors:
V6 unsupported dollar figure '$400' - not derivable from the data
V1 report cites unknown evidence [FAKE-ID]

Rewrite the full JSON. Fix every listed error. Remove or rephrase any figure that is not derivable
from the DATA block. Do not introduce new numbers. Keep the parts that passed unchanged.
```

---

## Summary

| Call | system | user | Mechanism |
|---|---|---|---|
| 1 | `10_tool_agent.md` | one-line task | function calling |
| 2 | `20_analyst_system.md` | DATA block + `30_output_schema.md` | JSON mode + evidence IDs |
| 3 | `20_analyst_system.md` | `40_repair.md` + error list | reject and re-prompt |

**None of these prompts is typed by a human.** They are assembled by code from fixed templates,
with data and error lists injected. That is what "design prompts that produce structured,
reproducible output" means in practice.
