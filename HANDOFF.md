# Handoff - three teammates, eleven days

> Status: 2026-11-18. Deadline **11/29 23:59** (11 days).
> Companies chosen: **NVDA + MSFT**. Read `README.md` first for how the pipeline works.

---

## 0. The one-minute version

This repository is not a scaffold: it is a working pipeline that already produces the
deliverable. Open `examples/NVDA_2026-11-17_report.pdf` and `examples/MSFT_2026-11-17_report.pdf`
before discussing anything else - those five-page notes are what the code makes today.

What is missing is **the recording** and **report depth**, not feasibility.

---

## 1. Status against the brief

| # | Requirement | Status | Note |
|---|---|---|---|
| 1 | Team of 2-3 (by Oct 5) | n/a | process item, not visible in the repo |
| 2 | Pick 2-3 companies from the list | done | NVDA + MSFT |
| 3 | Multi-step LLM agent | done | A fetch -> C compute -> D analyse -> E validate |
| 4 | Tool / function calling | done | three tools, the model chooses |
| 5 | Yahoo prices + SEC 10-K/10-Q + transcripts | partial | prices yes, 10-K yes, **10-Q no, transcripts no** |
| 6 | Recent and forward-looking | partial | recent is solid; forward is still qualitative |
| 7 | Source code + prompts | done | four prompts, plus a transcript of a real run |
| 8 | One report per company, <=10 A4 pages | done | five pages each, asserted |
| 9 | <=10 minute recording | **not started** | the only hard gap |
| 10 | Submit by 11/29 23:59 | on track | |

Seven of ten are done or nearly done. **The recording is the one item with zero progress.**

---

## 2. What is already finished (do not rewrite it)

- **Data layer**: SEC companyfacts (10-K / 20-F, tag-generation aware) + Yahoo dailies, with an on-disk cache
- **Tool layer**: `get_price` / `get_financials` / `calculate_ratio`, one envelope, never raises at the model
- **Analysis**: JSON-mode structured output with a fixed schema
- **Validation**: V1-V8 including one rewrite round and sentence redaction
- **Delivery**: Markdown + A4 PDF with a page-count assertion
- **7 tests**, including reverse cases ("a fabricated price target must be blocked")
- **Two real reports** in `examples/`

---

## 3. What is left, in priority order

| Priority | Task | Est. | Why it matters |
|---|---|---|---|
| **P0** | Recording: script -> screen capture -> edit | 5h | a hard deliverable, zero progress |
| P1 | 10-K narrative excerpts (risk factors / MD&A) | 6h | the only real lever on coverage: sections 3 and 8 are thin |
| P1 | Forward-looking rewrite (drive scenarios off capex and revenue trends, still no price targets) | 2h | currently the weakest section |
| P2 | 10-Q quarterly data | 4h | sharper "recent" view |
| P2 | Peer valuation | 4h | section 6 has a single P/E |

Eleven days x 3 people is roughly 45-60 person-hours; P0 + P1 is 13h. **Do not start P2 before P0 is done.**

---

## 4. Division of labour

| Role | Owns | Files | Deliverable |
|---|---|---|---|
| **A - data and tools** | 10-K narrative, 10-Q, peer valuation | `live/sources.py`, `live/tools.py` | one new tool; sections 3 and 6 stop saying "data unavailable" |
| **B - LLM and analysis** | forward-looking, tone, validation tuning | `prompts/`, `live/agents.py` | forward section backed by data; lower V8 false-positive rate |
| **C - report and delivery** | recording, layout, submission bundle | `live/report.py`, `live/pdf.py`, `run_batch.py` | a <=10 min recording and the final package |

**Interface discipline**

- `models.py` is the shared contract. Changing it affects everyone - announce it first.
- `validate_live` is the shared gate. Whoever changes code runs the tests; all 7 must stay green.
- Add features inside `live/` submodules. **Do not change the CLI argument names** - the
  recording script will use the current commands verbatim.

---

## 5. First day

```bash
pip install -r requirements.txt
python check_api.py                                                   # three [OK] lines
python -m company_research --ticker NVDA --as-of 2026-11-17 --mock-llm # no quota spent
python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf      # real run
```

Open `outputs/NVDA/NVDA_2026-11-17_report.pdf` and compare it with `examples/`.

**Running the tests without pytest:**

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

## 6. Traps and red lines (all of these actually happened)

### 0. Do not "restore" what was deleted

A simplification pass on 11/18 removed the second, parallel pipeline. Do not bring it back:

| Removed | Why |
|---|---|
| `analysis.py`, `metrics.py`, `pipeline.py`, `report.py`, `sources.py`, `validation.py` at package root | only used by the removed `--source fixture` path; two pipelines makes teammates edit the wrong file |
| `fixtures/` | fake data; real data takes 30 seconds |
| `test_prototype.py` (3 tests) | it tested the removed path |
| `--source` flag | one pipeline now, no mode to choose |
| `*_report.html` next to the PDF | intermediate artefact, deleted after rendering |

Offline capability is not lost: `--mock-llm` still uses real data and only swaps the narrative.

### 1. Never pick "the first XBRL tag that has data"

NVDA's `RevenueFromContractWithCustomer...` stops at FY2022; recent years use `Revenues`.
An earlier version took the first tag with data and **published a four-year-old fiscal year as
current, with validation fully green**. The code now picks the tag with the newest coverage and a
`STALE` guard rejects periods older than 550 days. Do not undo this.

### 2. No price targets

The first model draft wrote "could reach $400"; V6 blocked it. That is the design, not a false positive.
Scenarios describe conditions ("if gross margin holds while capex grows..."), never price levels.

### 3. The page cap is hard

Ten A4 pages maximum. V7 counts pages and fails above it. Adding material means removing material.

### 4. Redaction shortens the report

When validation fails, sentences carrying unverifiable figures are deleted (the count is recorded in
the manifest as `redacted_sentences`). That keeps accuracy high and **makes the forward-looking part
thinner** - which is exactly what P1 is for.

### 5. The key is shared on purpose

`.env` is committed: the account has free quota and no balance. Do not paste the key into slides,
issue trackers or screenshots. If it gets abused, rotate it in the console and update `.env`.

### 6. Environment

- No LibreOffice needed; PDF depends on **Chrome or Edge** headless.
- Inside a restricted sandbox Chrome cannot start (it needs named pipes). A normal terminal is fine.
- Without a browser, `--pdf` degrades to a warning and the Markdown is still written.
- `glm-4.7-flash` is rate limited at peak; the fallback chain usually answers, and the manifest
  records `served_by`.

---

## 7. How to extend

### Another company

Change `--tickers`. First confirm it files a 10-K or 20-F:

```bash
python -m company_research --ticker PLTR --as-of 2026-11-17 --mock-llm
```

`NO_DATA` means no annual XBRL - A-shares, Korean, Taiwanese and Tokyo listings, or filers that
report only quarterly. Supporting Asia needs a new adapter in `live/sources.py` producing the same
`Evidence` objects; budget 6-8 hours and do not start it inside 11 days.

### A new tool

1. Add the function spec to `SPECS` in `live/tools.py`
2. Implement it in `Toolbox`, returning `{ok, data, evidence, error}`
3. Tell the model when to use it in `prompts/10_tool_agent.md`

### Report layout

`live/report.py` owns the content structure; the `CSS` block in `live/pdf.py` owns the layout
(A4, type sizes, table borders). Re-run with `--pdf` and watch the page count afterwards.

---

## 8. Submission checklist

- [ ] `examples/` holds the **latest** two reports (re-run and overwrite)
- [ ] 7 tests green
- [ ] `git status` shows no `outputs/`, no `cache/`
- [ ] `prompts/` holds all four files plus the index and the transcript
- [ ] the recording is <=10 minutes, plays, and shows a real run
- [ ] every command in `README.md` has actually been typed once
- [ ] both PDFs are at most 10 pages (currently five each)

---

## 9. Ten-second reference

| I want to... | Command |
|---|---|
| run one company | `python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf` |
| run two | `python run_batch.py --tickers NVDA,MSFT --as-of 2026-11-17 --pdf` |
| spend no quota | add `--mock-llm` |
| check the key | `python check_api.py` |
| see output | `outputs/<TICKER>/` |
| see samples | `examples/` |

---

## 10. One sentence

> The data is real (SEC + Yahoo), the arithmetic is ours, and the model only explains.
> If it tries to invent a number, the code stops it. The next eleven days are about the
> recording and report depth, not about rewriting.
