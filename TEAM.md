# Team

Three people, three jobs. Read this first, then `HANDOFF.md` for status and `README.md`
for how the pipeline works.

| Who | Owns | Definition of done |
|---|---|---|
| **You (code)** | data, evidence, draft report, fact sheets | two runs frozen, `facts/` written, `report.draft.md` regenerable |
| **B (report)** | the words | `report.final.md` for both companies, every figure cited, <=10 A4 pages |
| **A (video)** | the recording | <=10 minutes, plays, shows a real run |

## The one rule

**Numbers are the code's job. Words are B's job.**

B may reuse any number that is already in `facts/<TICKER>.md` or the draft. B may not
introduce a number that is not there - not from memory, not from a news article, not
"approximately". If a number is needed, ask the code owner; the pipeline has to produce it,
otherwise nobody can verify it.

## Who edits what

| Path | Owner | Notes |
|---|---|---|
| `company_research/`, `prompts/`, `tests/` | code | B and A read, never edit |
| `facts/<TICKER>.md` | code | B's starting point, read-only |
| `examples/<TICKER>_2026-11-17_report.md` | code | the machine draft; regenerating overwrites it |
| `<TICKER>_final.md` (repo root) | **B** | the only file B edits; this is what gets submitted |
| `RECORDING.md` | **A** | plan and shot list |
| `README.md`, `HANDOFF.md` | code | |

**Never edit `examples/`.** Re-running the pipeline overwrites those files without warning.
Copy the one you want to work on to `<TICKER>_final.md` first.

## Branches

```
main                  the demo that works, never broken
feat/report-content   B
feat/recording        A (usually just RECORDING.md and links)
```

Merge to `main` only when the thing works. If `main` breaks, nobody can record.

## Start in five minutes

```bash
git clone <repo>
cd <repo>
pip install -r requirements.txt
python check_api.py                      # three [OK] lines
python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf
```

No key needed: `.env` ships with the repo.

## What to hand back

- **B**: `NVDA_final.md`, `MSFT_final.md`, both <=10 pages after export, and a note of any
  number you wanted but could not find (that is a signal the pipeline should produce it).
- **A**: the video file plus a one-line note of anything that failed on camera.
