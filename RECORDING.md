# Recording plan

Owner: **Man Leong Szeto**. Plan and shot list only; the commands live in `README.md`.

<=10 minutes. The brief asks for the **framework and method** - how the LLM analyses the data it
fetched - not a reading of the company reports.

## Structure

| Minutes | What | On screen |
|---|---|---|
| 0:00-0:30 | One sentence: ticker in, a frozen bundle of facts, quotes and cited claims out | `materials/2026-11-17_v1/INDEX.md` |
| 0:30-2:30 | The architecture: five stages, and who does what in each | `README.md` stage diagram |
| 2:30-6:00 | One real run, live | terminal: `python -m company_research --ticker NVDA --as-of 2026-11-17` |
| 6:00-8:00 | The validation: what the code refuses to accept | `NVDA/run/validation.json`, plus the V6 catch below |
| 8:00-9:30 | Why NVDA and MSFT together: supplier and buyer of the same capex cycle | `MSFT/START_HERE.md` capex line vs `NVDA/facts.jsonl` |
| 9:30-10:00 | Limits: no transcripts; forward-looking is assumption-based | say it plainly |

## The three points worth making

1. **Every number has an ID.** Open `NVDA/facts.jsonl`: each line carries something like
   `NVDA-SEC-FY2026-REV`, and `evidence.jsonl` resolves that to an SEC accession URL.
2. **The code computes, the model explains.** Ratios are recomputed in Python; V3 re-derives them
   from the raw evidence and rejects a mismatch above 1e-6. The model writes claims, never figures.
3. **It caught the model inventing a price target.** An early draft wrote "could reach $400"; V6
   rejected any dollar figure that cannot be derived from the data, and the model rewrote the
   sentence. **This is the strongest 30 seconds in the recording** - it proves this is not a
   wrapper around a chat box.

## Fallbacks

| Problem on camera | Do this |
|---|---|
| API rate limit (429) | add `--mock-llm`: data stays real, only the claims are templated, and the manifest says `is_mock: true` |
| no network | play the pre-recorded run |
| slow machine | record the run once beforehand and cut into the bundle |
| a bundle already exists | use `--version v2`; a frozen version is never overwritten |

Record the live run once beforehand anyway. Editing is easier than retrying.

## Before recording

- [ ] `python check_api.py` shows three `[OK]`
- [ ] terminal font large enough for 1080p
- [ ] `materials/2026-11-17_v1/NVDA/START_HERE.md` open in an editor, facts and claims visible
- [ ] notifications off, no personal files on screen
- [ ] say "NVDA" and "MSFT" out loud once so the audio is checkable

## What not to do

- Do not read the report page by page.
- Do not show a failing run (use `--mock-llm` instead).
- Do not claim more than the pipeline does: it does not read earnings-call transcripts, and its
  forward view is an explicit assumption table, not a forecast.
