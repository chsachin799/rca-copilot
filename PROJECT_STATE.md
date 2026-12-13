# PROJECT_STATE (handoff file, update at the end of every phase)

## Project
RCA Copilot: multi-agent incident root-cause analysis (LangGraph + custom MCP + RAG + evals + security + human approval).
Constraints: $0 (free tiers only), 8 GB RAM laptop, replay-first evals. See docs/prompts/.
Repo: https://github.com/chsachin799/rca-copilot

## Phase tracker
- [x] Phase 0: Scaffold
- [ ] Phase 1: Demo app + fault injection + ground truth   <- CURRENT (1A blocked: Docker not running)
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
- Phase 1A (code & unit tests ready, live Docker E2E pending): Implemented `demo_app/services/{gateway,checkout,payment,inventory}` + `common.py` (JSONL logs capped at 20 MB, Prometheus metrics, `X-Trace-Id` propagation, SHA-256 content-hash `ConfigWatcher` polling every 2s), `scripts/init_config_repo.py`, `scripts/loadgen.py`, `docker-compose.core.yml` (total mem_limit ~1.2 GB), Prometheus + Alertmanager configs, `api/main.py` webhook receiver, `fault_injection/injector.py` + `s01.yaml`, and offline unit tests in `tests/test_phase1a.py`.

## Known issues / blockers
- **Docker not running (blocks Phase 1A steps 6 & 9):** `docker info` failed (`open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified`) and `wsl -l -v` shows `docker-desktop` is `Stopped`. Live stack startup (`up-core`), end-to-end `s01` alert verification, `docker stats --no-stream`, and `docs/phase1a_report.md` cannot run until Docker Desktop is started.

## Next steps
1. Start Docker Desktop on Windows, then run Phase 1A live end-to-end verification (`up-core`, `loadgen.py`, `inject s01`, verify alert webhook in `data/alerts/`, `revert s01`, capture `docker stats --no-stream` into `docs/phase1a_report.md`), commit, and push before starting Phase 1B.

## Model log (which model did which phase)
| Phase | Model used | Notes |
|---|---|---|
| Phase 0 | Cline | Scaffold, frozen interface stubs, PowerShell task runner, contract tests |
| Phase 1A | Gemini | Verified/hardened Phase 1A services & packaging, added unit tests (`tests/test_phase1a.py`), updated docs; blocked on Docker not running for live E2E |
