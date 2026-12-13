# PROJECT_STATE (handoff file, update at the end of every phase)

## Project
RCA Copilot: multi-agent incident root-cause analysis (LangGraph + custom MCP + RAG + evals + security + human approval).
Constraints: $0 (free tiers only), 8 GB RAM laptop, replay-first evals. See docs/prompts/.
Repo: https://github.com/chsachin799/rca-copilot

## Phase tracker
- [x] Phase 0: Scaffold
- [ ] Phase 1: Demo app + fault injection + ground truth   <- NEXT
- [ ] Phase 2: Custom MCP server + RAG
- [ ] Phase 3: Baselines + eval harness
- [ ] Phase 4: Multi-agent + ablations
- [ ] Phase 5: Security, approval, optimization
- [ ] Phase 6: UI, tests, CI, free deploy, docs

## Decisions made (fill as decided)
- Tracing: JSONL primary (evals/dev) + Langfuse Cloud Hobby optional (showcase demos only)
- LLM providers wired: Groq + Google AI Studio (Gemini) stubs in `agents/llm.py`; OpenRouter, Cerebras, NVIDIA NIM listed as TODO in `config/limits.yaml`
- Free deployment target: Streamlit Community Cloud (replay-only precomputed outputs; Hugging Face Spaces backup)
- Embedding model: TBD
- Reranker: TBD

## Frozen interfaces (do not change without asking)
- agents/state.py: `RootCauseCategory`, `EvidenceItem`, `Hypothesis`, `RCAReport`, `IncidentState`
- agents/llm.py: `LLMMessage`, `LLMRequest`, `LLMResponse`, `LLMClient` (Protocol), `BaseLLMProvider`, `GroqProvider`, `GeminiProvider`
- MCP tool signatures: TBD (Phase 2)

## Done so far
- Phase 0: Git repo initialized, `.gitignore` (with `.env` excluded), directory skeleton, `pyproject.toml` (minimal deps: `pydantic`, `pyyaml`, `ruff`, `pytest`), `.env.example`, `config/limits.yaml`, `Makefile`, `scripts/tasks.ps1`, `docker-compose.core.yml`, `.github/workflows/ci.yml`, `README.md`, `docs/FREE_KEYS.md`, frozen interface stubs in `agents/state.py` & `agents/llm.py`, and contract tests in `tests/test_contracts.py`.

## Known issues / blockers
(none)

## Next steps
1. Phase 0: give plan summary, then scaffold repo, Makefile, CI skeleton, lint/test setup.

## Model log (which model did which phase)
| Phase | Model used | Notes |
|---|---|---|
| Phase 0 | Cline | Scaffold, frozen interface stubs, PowerShell task runner, contract tests |
