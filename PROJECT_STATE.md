# PROJECT_STATE (handoff file, update at the end of every phase)

## Project
RCA Copilot: multi-agent incident root-cause analysis (LangGraph + custom MCP + RAG + evals + security + human approval).
Constraints: $0 (free tiers only), 8 GB RAM laptop, replay-first evals. See docs/prompts/.
Repo: https://github.com/chsachin799/rca-copilot

## Phase tracker
- [x] Phase 0: Scaffold
- [x] Phase 1: Demo app + fault injection + ground truth
- [x] Phase 2: Custom MCP server + RAG
- [x] Phase 3: Baselines + eval harness
- [x] Phase 4: Multi-agent + ablations (code & tests complete; live `run_ablations` pending user run)
- [x] Phase 5: Security, approval, optimization
- [x] Phase 6: UI, tests, CI, free deploy, docs   <- CURRENT

## Decisions made (fill as decided)
- Tracing: JSONL primary (evals/dev) + Langfuse Cloud Hobby optional (showcase demos only)
- LLM providers wired: Gemini (`gemini-3.5-flash-lite`, 15 RPM / 250k TPM / 1500 req/day) primary + Groq (`qwen/qwen3.8-27b`, 30 RPM / 8k TPM / 100 req/day) failover in `config/limits.yaml` & `agents/llm_adapters.py` (verified live; retired `llama-3.1-8b-instant` & `gemini-2.5-flash-lite` returned 404).
- Free deployment target: Streamlit Community Cloud (replay-only precomputed outputs; Hugging Face Spaces backup)
- Embedding model: Pure-Python deterministic TF-IDF (`TfidfEmbedder`) default for CI/offline zero-download speed + optional ONNX `FastEmbedEmbedder` (`BAAI/bge-small-en-v1.5`, no torch)
- Reranker: Zero-torch `LightReranker` (lexical + heading + bigram + doc-type scorer; lifted dev R@1 0.40->0.70 on fixed and R@3 0.60->0.85 on heading_aware)
- LLM failover & cache: Implemented `agents/llm_adapters.py` (`OpenAICompatibleProvider`, `DiskLLMCache` in `.cache/llm_cache.jsonl`, `FailoverLLMRouter` across `config/limits.yaml` enabled providers) behind the frozen `agents/llm.py` contract without modifying `agents/llm.py`.
- Eval harness & faithfulness: Programmatic evidence verification (`evals/metrics.py`) checks every `EvidenceItem.source_ref` against real replay artifacts; `--split test` is blocked unless `--final` is passed and audited to `evals/results/test_split_audit.jsonl`.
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
- Phase 3: Audited all 40 replay scenarios (`docs/scenario_audit.md`) and symmetrically hardened 4 dev + 4 test scenarios; re-ran `rule_based` (`0.75 +/- 0.00`, `1.00` faith, `1.00` abstain, `0` reqs) and `single_agent` (`0.55 +/- 0.00`, `1.00` faith, `1.00` abstain, `74` reqs, `4` context_overflow) on `dev` (`n=20`), saved in `evals/results/baseline_dev.{md,json}`.
- Phase 4: Implemented LangGraph multi-agent workflow (`agents/graph.py`), ablation runner (`evals/run_ablations.py`), and `tests/test_phase4.py`. Live `run_ablations` on `dev`/`test` is pending user execution.
- Phase 5: Implemented prompt-injection defenses & tool allowlist (`agents/security.py`), human approval gate (`agents/actions.py`), context budget manager (`agents/context.py`), JSONL tracing (`agents/tracing.py`), `evals/security_eval.py` (`undefended_ASR=1.00`, `defended_ASR=0.00`), `scripts/cost_summary.py`, and `tests/test_phase5.py`.
- Phase 6: Built offline Streamlit replay UI (`ui/app.py`), `evals/ci_eval.py`, `evals/ci_threshold.yaml`, `README.md`, `docs/DEPLOY.md`, `docs/INTERVIEW.md`, and `docs/DEMO_SCRIPT.md`; all 34 tests and `ruff check .` pass.

## Known issues / blockers
- **v1 results INVALID:** Archived v1 runs (`evals/results/runs_v1_contaminated/` and `evals/results/failure_analysis_dev.md`) are contaminated and must not be used. Clean pinned v2 analysis is in `evals/results/failure_analysis_dev_v2.md`.

## Freeze: `dev-frozen-v2` (2026-12-20)
> **FREEZE RULE:** No agent code or prompt may change before the held-out `test` split run completes.
- **Git tag:** `dev-frozen-v2`
- **Base code commit:** `2aa808fba9a9076144f66b59c14cd3483eb8f5b0`
- **Pinned provider / model:** `gemini` / `gemini-3.5-flash-lite` (`--disable-failover`, `min_interval_s=6.0`, `max_retries=10`)
- **Sampling temperature:** `0.0` (cache key now includes `run_id` so `r1`, `r2`, `r3` are independent samples)
- **File SHA-256 hashes:**
  - `agents/graph.py`: `54EC9D0F6362BB02D2D90C308E508F5BB4FF19C9A8D31660B88ED4B100399417`
  - `baselines/single_agent.py`: `59CCAD8A4B736A9226D67EA4659A4483D3E2EB8B8C4556D1AB6691A9A46E2A18`
  - `config/limits.yaml`: `DC0C861E764BBD4F5C151F0998767A4B7D1491A2DFC2CE293F22935E741FB797`
- **Finalists for held-out `test` split (4 systems × 3 runs):** `rule_based`, `single_agent`, `multi_no_verifier`, `multi_verifier` (`multi_no_rerank` and `multi_no_context` stay dev-only).
- **Estimated test requests (4 systems × 3 runs, n=20):** `(0 + 4 + 3 + 4) * 20 * 3 = 660` reqs (~1 day under 1500 req/day cap; actual v2 dev observed `(0+58+59+85)*3 = 606` reqs).

## Next steps
1. Run `python -m evals.run_ablations --systems rule_based single_agent multi_no_verifier multi_verifier --split test --runs 3 --final --pin-provider gemini --pin-model gemini-3.5-flash-lite --disable-failover --out-md ablation_test.md --out-json ablation_test.json` (resumable; do not modify code/prompts before completion).

## Model log (which model did which phase)
| Phase | Model used | Notes |
|---|---|---|
| Phase 0 | Cline | Scaffold, frozen interface stubs, PowerShell runner, contract tests |
| Phase 1A | Gemini | Live E2E `s01` verification, `docker stats` (~304 MiB), `docs/phase1a_report.md`, unit tests (`tests/test_phase1a.py`) |
| Phase 1B | Gemini | Remaining fault switches, 40 scenarios + splits, 40 compressed replay snapshots (`evals/replay/`), replay loader & tests |
| Phase 2 | Gemini | Custom `observability-mcp` server, 30-doc `knowledge/` corpus, hybrid RAG + reranker, `retrieval_eval.{json,md}`, 21 tests passing |
| Phase 3 | Gemini | Scenario leakage audit, symmetric 8-scenario hardening, live Baseline A (`0.75`) + Baseline B (`0.55`) on `dev`, `baseline_dev.{md,json}` |
