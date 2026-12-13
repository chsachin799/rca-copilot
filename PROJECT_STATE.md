# PROJECT_STATE (handoff file, update at the end of every phase)

## Project
RCA Copilot: multi-agent incident root-cause analysis (LangGraph + custom MCP + RAG + evals + security + human approval).
Constraints: $0 (free tiers only), 8 GB RAM laptop, replay-first evals. See docs/prompts/.
Repo: https://github.com/chsachin799/rca-copilot

## Phase tracker
- [x] Phase 0: Scaffold
- [x] Phase 1: Demo app + fault injection + ground truth
- [x] Phase 2: Custom MCP server + RAG
- [ ] Phase 3: Baselines + eval harness   <- CURRENT
- [ ] Phase 4: Multi-agent + ablations
- [ ] Phase 5: Security, approval, optimization
- [ ] Phase 6: UI, tests, CI, free deploy, docs

## Decisions made (fill as decided)
- Tracing: JSONL primary (evals/dev) + Langfuse Cloud Hobby optional (showcase demos only)
- LLM providers wired: Groq + Google AI Studio (Gemini) stubs in `agents/llm.py`; OpenRouter, Cerebras, NVIDIA NIM listed as TODO in `config/limits.yaml`
- Free deployment target: Streamlit Community Cloud (replay-only precomputed outputs; Hugging Face Spaces backup)
- Embedding model: Pure-Python deterministic TF-IDF (`TfidfEmbedder`) default for CI/offline zero-download speed + optional ONNX `FastEmbedEmbedder` (`BAAI/bge-small-en-v1.5`, no torch)
- Reranker: Zero-torch `LightReranker` (lexical + heading + bigram + doc-type scorer; lifted dev R@1 0.40->0.70 on fixed and R@3 0.60->0.85 on heading_aware)
- Phase 1A pool_size & timeout tuning: Set baseline `checkout.pool_size: 10` (`5` on other services) in `demo_app/config_template/services.yaml`; `s01` sets `checkout.pool_size: 1` with `0.2s` DB query (`pg_sleep(0.2)`) and `0.35s` pool timeout so `loadgen.py --concurrency 5` deterministically triggers `PoolTimeout`.
- Packaging flat-layout fix: Added `[tool.setuptools.packages.find]` to `pyproject.toml` so `pip install -e ".[dev]"` succeeds in CI and local venvs.
- Phase 1B fault switches: `crash` returns HTTP 503 on `/health` and service endpoints while keeping `ConfigWatcher` alive for clean revert; `BoundedMemoryLeaker` caps allocations at `MAX_MEMORY_LEAK_MB = 96` (below `128m` container `mem_limit`) and triggers `MemoryExhaustedError` at `>=64` MB; `bad_dependency_url` overrides downstream target URLs on `gateway`/`checkout` (502) and raises `BadDependencyError` on leaf services; `deploy_version` logged on reload/errors.
- Scenarios & split: 40 scenarios (`s01`–`s40`) covering all 8 `RootCauseCategory` fault types plus 4 `unanswerable` (`unknown`) abstention scenarios, stratified 20 `dev` / 20 `test` in `evals/splits.yaml`.
- Replay snapshots: Recorded all 40 live scenarios into compressed `evals/replay/<id>.json.gz` (~181 KiB total) with `evals/replay_loader.py` so Phases 2–6 run offline without Docker.

## Frozen interfaces (do not change without asking)
- agents/state.py: `RootCauseCategory`, `EvidenceItem`, `Hypothesis`, `RCAReport`, `IncidentState`
- agents/llm.py: `LLMMessage`, `LLMRequest`, `LLMResponse`, `LLMClient` (Protocol), `BaseLLMProvider`, `GroqProvider`, `GeminiProvider`
- MCP tool signatures: `query_logs`, `get_metrics`, `get_traces`, `list_recent_changes`, `list_alerts` in `mcp_servers/observability_mcp/server.py` (all read-only, Pydantic-validated, size-capped; policy in `config/tool_allowlist.yaml`)

## Done so far
- Phase 0: Git repo initialized, `.gitignore` (with `.env` excluded), directory skeleton, `pyproject.toml` (minimal deps: `pydantic`, `pyyaml`, `ruff`, `pytest`), `.env.example`, `config/limits.yaml`, `Makefile`, `scripts/tasks.ps1`, `docker-compose.core.yml`, `.github/workflows/ci.yml`, `README.md`, `docs/FREE_KEYS.md`, frozen interface stubs in `agents/state.py` & `agents/llm.py`, and contract tests in `tests/test_contracts.py`.
- Phase 1A: Live E2E verified (`s01` `db_pool_exhaustion` injected `318be23` -> `db pool exhausted` 503 errors -> Prometheus `HighErrorRate` + `HighLatencyP95` fired -> Alertmanager webhook saved JSON in `data/alerts/` -> reverted `d537dad` -> `Load finished: ok=76 err=0`). Total live RAM across 8 containers: ~304.4 MiB (<2 GB). Evidence saved in `docs/phase1a_report.md`.
- Phase 1B: Implemented remaining fault switches (`crash`, bounded `memory_leak_mb` capped at 96 MB, `bad_dependency_url`, `deploy_version`), normalized 40 scenarios (`s01`–`s40`) with 4 unanswerable abstention cases and stratified 20/20 split in `evals/splits.yaml`, recorded all 40 live compressed snapshots to `evals/replay/*.json.gz` (~181 KiB total, Docker memory ~309.5 MiB after full sweep), added `evals/replay_loader.py` and `tests/test_phase1b.py` (`13 passed`, offline with Docker stopped).
- Phase 2: Built read-only `observability-mcp` stdio server (`mcp_servers/observability_mcp/`) with live (DuckDB + Prometheus + git) and replay backends + `config/tool_allowlist.yaml`; authored 30 markdown docs in `knowledge/` (16 runbooks, 10 incidents, 4 paraphrased public postmortems with URLs); built hybrid RAG (`rag/`: fixed vs heading-aware chunking, `TfidfEmbedder` + `FastEmbedEmbedder`, `InMemoryVectorStore` + `PgVectorStore`, `BM25Okapi`, RRF, `LightReranker`); ran dev retrieval eval saved to `evals/results/retrieval_eval.{json,md}` (`fixed hybrid+rerank`: R@1=0.70, R@5=0.95, MRR=0.76; `heading_aware hybrid+rerank`: R@3=0.85, R@5=0.90).

## Known issues / blockers
(none)

## Next steps
1. Phase 3: Implement eval harness (dev vs `--final` test guard, N runs mean/std, programmatic faithfulness, trajectory, abstention, failure taxonomy), Baseline A (rule-based, no LLM), LLM provider failover/cache adapters in `agents/llm_adapters.py`, Baseline B (single ReAct agent), and run baselines on `dev`.

## Model log (which model did which phase)
| Phase | Model used | Notes |
|---|---|---|
| Phase 0 | Cline | Scaffold, frozen interface stubs, PowerShell runner, contract tests |
| Phase 1A | Gemini | Live E2E `s01` verification, `docker stats` (~304 MiB), `docs/phase1a_report.md`, unit tests (`tests/test_phase1a.py`) |
| Phase 1B | Gemini | Remaining fault switches, 40 scenarios + splits, 40 compressed replay snapshots (`evals/replay/`), replay loader & tests |
| Phase 2 | Gemini | Custom `observability-mcp` server, 30-doc `knowledge/` corpus, hybrid RAG + reranker, `retrieval_eval.{json,md}`, 21 tests passing |
