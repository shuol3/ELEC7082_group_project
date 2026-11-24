# Prompt index

The "prompts" deliverable is these four files. **All of them are sent to the model**;
none of them is user input. The user side is only the CLI arguments
(`--ticker` / `--as-of`), which are parameters, not prompts.

Edit any file and the prompt version recorded in the run manifest changes automatically
(it is the first 8 hex characters of the file's SHA-1).

| File | Stage | Sent as | Version | What changing it affects |
|---|---|---|---|---|
| `10_tool_agent.md` | A - data gathering | `system` of call 1 | `3afe075e` | whether the model calls tools, how many, what it does on failure |
| `20_analyst_system.md` | D - claims | `system` of call 2 | `73421003` | tone, citation rules, anti-hallucination red lines, paragraph shape |
| `30_output_schema.md` | D - claims | end of the `user` message of call 2 | `4e1e043b` | the JSON contract; changes here affect report rendering |
| `40_repair.md` | E - self-healing | call 3, only on the legacy report path | `a123c36d` | how the model corrects itself; `{errors}` is substituted |

The prompt actually sent is now written **per run**: `materials/<as_of>_<v>/<TICKER>/run/prompt_transcript.md`.
`00_prompt_transcript.md` is a historical example from the report era and is kept for reference only.

## Design rules

1. **One rule per line, numbered so it can be cited.** A validation error can say "violates rule 3".
2. **Prohibition beats suggestion.** "NEVER write [ID1, ID2]" works far better than "prefer one ID per bracket".
3. **Show the shape, not the numbers.** Examples use `<FY_value>` placeholders so the model cannot copy figures.
4. **Tell it what to say when data is missing.** A model with no data and no escape hatch invents one.
6. **One claim, one judgement.** The output is atomic claims, not report sections, so a writer can
   accept or reject each one and a validator can point at the exact failing claim.
5. **Let it compute, but demand the arithmetic be reproducible.** Derived figures (deltas, growth, bps)
   are allowed and recomputed by code; forecasts and price targets remain banned — those are
   assumptions, not facts.
