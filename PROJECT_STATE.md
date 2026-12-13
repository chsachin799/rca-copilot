# PROJECT_STATE (handoff file, update at the end of every phase)

## Project
RCA Copilot: multi-agent incident root-cause analysis (LangGraph + custom MCP + RAG + evals + security + human approval).
Constraints: $0 (free tiers only), 8 GB RAM laptop, replay-first evals. See docs/prompts/.
Repo: https://github.com/chsachin799/rca-copilot

## Phase tracker
- [x] Phase 0: Scaffold
- [ ] Phase 1: Demo app + fault injection + ground truth   <- CURRENT (1A complete, starting 1B)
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
- Phase 1A pool_size & timeout tuning: Set baseline `checkout.pool_size: 10` (`5` on other services) in `demo_app/config_template/services.yaml`; `s01` sets `checkout.pool_size: 1` with `0.2s` DB query (`pg_sleep(0.2)`) and `0.35s` pool timeout so `loadgen.py --concurrency 5` deterministically triggers `PoolTimeout`.
- Packaging flat-layout fix: Added `[tool.setuptools.packages.find]` to `pyproject.toml` so `pip install -e ".[dev]"` succeeds in CI and local venvs.

## Frozen interfaces (do not change without asking)
- agents/state.py: `RootCauseCategory`, `EvidenceItem`, `Hypothesis`, `RCAReport`, `IncidentState`
- agents/llm.py: `LLMMessage`, `LLMRequest`, `LLMResponse`, `LLMClient` (Protocol), `BaseLLMProvider`, `GroqProvider`, `GeminiProvider`
- MCP tool signatures: TBD (Phase 2)

## Done so far
- Phase 0: Git repo initialized, `.gitignore` (with `.env` excluded), directory skeleton, `pyproject.toml` (minimal deps: `pydantic`, `pyyaml`, `ruff`, `pytest`), `.env.example`, `config/limits.yaml`, `Makefile`, `scripts/tasks.ps1`, `docker-compose.core.yml`, `.github/workflows/ci.yml`, `README.md`, `docs/FREE_KEYS.md`, frozen interface stubs in `agents/state.py` & `agents/llm.py`, and contract tests in `tests/test_contracts.py`.
- Phase 1A: Live E2E verified (`s01` `db_pool_exhaustion` injected `318be23` -> `db pool exhausted` 503 errors -> Prometheus `HighErrorRate` + `HighLatencyP95` fired -> Alertmanager webhook saved JSON in `data/alerts/` -> reverted `d537dad` -> `Load finished: ok=76 err=0`). Total live RAM across 8 containers: ~304.4 MiB (<2 GB). Evidence saved in `docs/phase1a_report.md`.

## Known issues / blockers
(none)

## Next steps
1. Phase 1B: Implement remaining fault switches (`crash`, bounded `memory_leak_mb`, `bad_dependency_url`, `service_down`, `slow_dependency`, `bad_deploy`), complete 40 scenarios + dev/test split (`evals/splits.yaml`) + unanswerable abstention scenarios, record compressed replay snapshots into `evals/replay/`, add replay loader + unit test.

## Model log (which model did which phase)
| Phase | Model used | Notes |
|---|---|---|
| Phase 0 | Cline | Scaffold, frozen interface stubs, PowerShell runner, contract tests |
| Phase 1A | Gemini | Live E2E `s01` verification, `docker stats` (~304 MiB), `docs/phase1a_report.md`, unit tests (`tests/test_phase1a.py`) |
