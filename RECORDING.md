# Recording plan

Owner: **Man Leong Szeto**. Plan and shot list only; the run itself lives in `README.md`.

<=10 minutes. The brief asks for the **framework and method** - how the LLM analyses the data
it fetched - not a reading of the two company reports.

## Structure

| Minutes | What | On screen |
|---|---|---|
| 0:00-0:30 | What the thing does, in one sentence: ticker in, validated A4 note out | the two PDFs, side by side |
| 0:30-2:30 | The architecture: five stages, and who does what in each | `README.md` stage diagram |
| 2:30-6:00 | One real run, live | terminal: `python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf` |
| 6:00-8:00 | The validation: what the code refuses to accept | report section 11, plus the V6 catch below |
| 8:00-9:30 | Why NVDA and MSFT together: supplier and buyer of the same capex cycle | `facts/MSFT.md` capex line vs `facts/NVDA.md` |
| 9:30-10:00 | Limits: no 10-Q, no transcripts, forward-looking is qualitative | say it plainly |

## The three points worth making

1. **Every number has an ID.** Open section 1 of the PDF: each figure carries something like
   `[NVDA-SEC-FY2026-REV]`, and section 10 shows where that came from (an SEC accession URL).
2. **The code computes, the model explains.** Ratios are recomputed by Python; V3 re-derives
   them from the raw evidence and rejects a mismatch above 1e-6.
3. **It caught the model inventing a price target.** The first draft wrote "could reach $400";
   V6 rejected any dollar figure that cannot be derived from the data, and the model rewrote
   the sentence. **This is the strongest 30 seconds in the whole recording** - it proves this is not a
   GPT wrapper.

## Fallbacks

| Problem on camera | Do this |
|---|---|
| API rate limit (429) | add `--mock-llm`; data stays real, only the narrative is templated |
| no network | play the pre-recorded run |
| slow machine | record the run once beforehand and cut to the PDF |
| PDF fails (no Chrome) | show the Markdown, say the PDF step is optional |

Record the live run once beforehand anyway. Editing is easier than retrying.

## Before recording

- [ ] `python check_api.py` shows three `[OK]`
- [ ] terminal font large enough for 1080p
- [ ] `examples/` open in a PDF viewer, section 1 and 11 visible
- [ ] notifications off, no personal files on screen
- [ ] say "NVDA" and "MSFT" out loud once so the audio is checkable

## What not to do

- Do not read the report page by page.
- Do not show a failing run (use `--mock-llm` instead).
- Do not claim more than the pipeline does: it does not fetch 10-Q, does not read earnings-call
  transcripts, and its forward-looking section is qualitative.
