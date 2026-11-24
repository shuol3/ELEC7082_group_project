# Course mapping

How the course's own framing lands in this repository. Short on purpose: one row per idea,
with the file that implements it.

| Course idea (Lecture 1 / 6 / 10) | Where it lives | Notes |
|---|---|---|
| Prompt engineering: structured output, explicit citation rules, allow "unknown", grounding, versioned prompts, temperature 0 | `prompts/`, `live/agents.py`, `live/llm.py` | four prompt files, each with a content hash recorded in the manifest; `LLM_TEMPERATURE=0` |
| Real tool / function calling: the model names the tool, the code executes it, results go back as observations | `live/tools.py`, `live/agents.py` | three tools plus two collectors; `run/tool_trace.json` records what was actually called, never a reconstruction |
| Math layer: report values, quarterly values, TTM, ratios and scenario outputs are computed by code | `live/agents.py::compute_metrics`, `live/quarters.py`, `live/materials.py::build_forward` | the model never computes a reported figure; scenario arithmetic is code |
| Self-correction without unbounded retries | `prompts/40_repair.md`, `live/agents.py::validate_live` | one rewrite; on the materials path an invalid claim is reported instead of silently dropped |
| Human-in-the-loop: a review queue, not "validation passed = correct" | `claims.jsonl` (`needs_human_review`), `manifest.json.missing` | a claim that cites nothing recognisable is flagged for a human, not deleted |
| Memory / reproducibility: cache, manifest, frozen evidence pack, versioning | `sources._cached_get`, `materials/<as_of>_<v>/run/manifest.json`, `--version` | a frozen directory is never overwritten; no vector DB, no memory framework |
| RAG | not implemented | the lecture marks it optional; section location here is deterministic (heading match), not embedding retrieval |
| No price prediction | `prompts/20_analyst_system.md` rule 6, `build_forward` | scenarios carry revenue growth and margin, never a share price |
| Adapt rather than build | `live/llm.py` | API models, prompt and tool adaptation, no training or fine-tuning |
| Quant 3.0 extension: Layer 2, self-reflection, memory, multi-agent | partially | self-correction and a versioned evidence memory exist; there is deliberately no extra agent - material assembly is deterministic code, because a second LLM writing facts would only add risk |

## Why there is no Writer agent

Lecture 6 suggests Data -> Analysis -> Writer. Here the Writer is a human (the teammate who
owns the report text), and the pipeline stops at validated material. Adding an LLM Writer would
either duplicate the report deliverable or introduce a second source of truth for numbers - both
worse for this project.

## Why the materials bundle, not a report

The report is one deliverable of three and it is owned by a teammate. What cannot be delegated
is the evidence: every figure traceable, every claim cited, every missing source named. That is
what this repository now produces.
