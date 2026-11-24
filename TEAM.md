# Team

Three people, three jobs. Read this first, then `HANDOFF.md` for status and `README.md`
for how the pipeline works.

| Person | Owns | Definition of done |
|---|---|---|
| **Shuo Li** | pipeline, prompts, materials bundle (facts, claims, excerpts, evidence) | NVDA and MSFT bundles frozen under `materials/`, tests green |
| **Qianyi Gao** | the words | `report.final.md` for both companies, every figure cited, <=10 A4 pages |
| **Man Leong Szeto** | the recording | <=10 minutes, plays, shows a real run |

## The one rule

**Numbers belong to Shuo Li. Words belong to Qianyi Gao.**

Qianyi may reuse any number that is already in `facts.jsonl` or the legacy draft. Qianyi may not
introduce a number that is not there - not from memory, not from a news article, not
"approximately". If a number is needed, ask Shuo Li; the pipeline has to produce it,
otherwise nobody can verify it.

## Who edits what

| Path | Owner | Notes |
|---|---|---|
| `company_research/`, `prompts/`, `tests/` | Shuo Li | Qianyi and Man Leong read, never edit |
| `materials/<as_of>_<v>/<TICKER>/` | Shuo Li | the bundle; frozen, never edited by hand |
| `examples/<TICKER>_2026-11-17_report.md` | Shuo Li | legacy report sample; not a source of numbers |
| `<TICKER>_final.md` (repo root) | **Qianyi Gao** | the only report file Qianyi edits; this is what gets submitted |
| `RECORDING.md` | **Man Leong Szeto** | plan and shot list |
| `README.md`, `HANDOFF.md`, `TEAM.md` | Shuo Li | |

**Never edit `materials/` or `examples/`.** Re-running the pipeline overwrites those files without warning.
Copy the legacy report to `<TICKER>_final.md` if a prose draft is needed.

## Branches

```
main                  the demo that works, never broken
feat/report-content   Qianyi Gao
feat/recording        Man Leong Szeto (usually just RECORDING.md and links)
```

Merge to `main` only when the thing works. If `main` breaks, Man Leong cannot record.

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

- **Qianyi Gao**: `NVDA_final.md`, `MSFT_final.md`, both <=10 pages after export, plus a note of
  any number that was wanted but not found (that is a signal the pipeline should produce it).
- **Man Leong Szeto**: the video file plus a one-line note of anything that failed on camera.
