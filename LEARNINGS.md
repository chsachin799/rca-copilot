# LEARNINGS (what failed, why, how I fixed it)
Write in your own words after every phase. This becomes interview gold.

## Phase 0
- What I built: Repo scaffold, `.gitignore`, `pyproject.toml` (minimal deps only), `config/limits.yaml`, `.env.example`, `Makefile`, `scripts/tasks.ps1`, `docker-compose.core.yml`, `.github/workflows/ci.yml`, `docs/FREE_KEYS.md`, `README.md`, frozen interface stubs (`agents/state.py`, `agents/llm.py`), and contract tests (`tests/test_contracts.py`).
- What failed:
- How I fixed it:
- What I would do differently:

## Phase 1A
- What I built: Four FastAPI demo services (`gateway`, `checkout`, `payment`, `inventory`) with shared JSONL rotating logging (20 MB cap), Prometheus metrics, `X-Trace-Id` propagation, and SHA-256 content-hash config hot-reload (`demo_app/services/common.py`); `scripts/init_config_repo.py` for an idempotent gitignored runtime config repo (`demo_app/config_repo/`); `fault_injection/injector.py` and `s01.yaml`; `docker-compose.core.yml` (services + Postgres + Prometheus + Alertmanager + `api/main.py` webhook receiver, all `mem_limit`-capped); `scripts/loadgen.py`; and offline unit tests in `tests/test_phase1a.py`.
- What failed:
- How I fixed it:
- What I would do differently:

## Phase 1B
- What I built: Remaining fault switches in `demo_app/services/` (`crash`, `BoundedMemoryLeaker` capped at 96 MB, `bad_dependency_url`, `deploy_version`), 40 stratified scenario YAMLs (`s01`–`s40` across 8 fault types + 4 unanswerable abstention cases) with `evals/splits.yaml` (20 dev / 20 test), `scripts/record_replay.py` to record live compressed snapshots into `evals/replay/*.json.gz` (~181 KiB total), `evals/replay_loader.py`, and offline unit tests in `tests/test_phase1b.py`.
- What failed:
- How I fixed it:
- What I would do differently:

## Phase 2
- What I built: Read-only `observability-mcp` stdio server (`mcp_servers/observability_mcp/`) supporting both replay snapshots and live DuckDB/Prometheus/git backends with Pydantic validation, size caps, timeouts, and `config/tool_allowlist.yaml`; 30-file `knowledge/` corpus (16 runbooks, 10 incidents, 4 paraphrased public postmortems); hybrid RAG pipeline (`rag/`) with fixed vs heading-aware chunkers, deterministic TF-IDF + optional ONNX `fastembed`, in-memory + `pgvector` stores, BM25 + RRF fusion, and `LightReranker`; retrieval eval (`evals/retrieval_eval.py`) + `evals/results/retrieval_eval.{json,md}` and Phase 2 unit tests (`tests/test_phase2_mcp.py`, `tests/test_phase2_rag.py`).
- What failed:
- How I fixed it:
- What I would do differently:

## Phase 3
- What I built: Free-tier LLM failover/rate-limit/disk-cache adapters (`agents/llm_adapters.py`) behind frozen `agents/llm.py`, scoring rubric (`evals/rubric.yaml`), programmatic faithfulness + trajectory + abstention metrics (`evals/metrics.py`), failure taxonomy (`evals/failure_taxonomy.py`), zero-LLM Baseline A (`baselines/rule_based.py`), ReAct Baseline B (`baselines/single_agent.py`), resumable replay eval harness (`evals/run_eval.py`) with `--final` test-split guard and request estimator, Baseline A `dev` results (`evals/results/baseline_dev.{md,json}`), and unit tests (`tests/test_phase3.py`).
- What failed:
- How I fixed it:
- What I would do differently:


## Phase 4 Dev Failure Analysis
- **Key finding:** On `dev` (`n=20`), `rule_based` (`0.75`) outperformed `single_agent` (`0.55`) and `multi_verifier` (`0.45`). `multi_verifier` abstained on `0/2` dev unanswerable scenarios (`s37`, `s38`) because `verifier_node` (`agents/graph.py` lines 530–532) only abstains on completely healthy traffic, whereas `s37`/`s38` have real latency spikes (`~4s`). `single_agent` abstained on `s37`/`s38` only because it hit `token budget exceeded`.
- **Other gaps:** `multi_verifier` also suffered from Pydantic JSON/schema errors (`s02`, `s15`, `s24`, `s37`) and `affected_service` / `category` mismatches (`s08`, `s20`, `s30`). See `evals/results/failure_analysis_dev.md`.

## Replay Bleed Bug & v2 Re-Recording
- **What the bug was:** `scripts/record_replay.py` recorded scenarios sequentially ~5.5 s apart without waiting for Prometheus `[1m]` `rate()` / `histogram_quantile()` rolling windows to clear after `revert_scenario()`.
- **How it was found:** Auditing `s37`–`s40` (unanswerable scenarios) revealed clean `INFO`-only logs and `0` alerts, but monotonically decaying `gateway` error rates (`21.3% -> 17.3% -> 13.3% -> 11.2%`) and p95 latencies (`4.24s -> 4.06s -> 3.78s -> 0.60s`). A full 40-scenario bleed audit (`docs/replay_bleed_audit.md`) flagged **33 / 40** `v1` snapshots.
- **Which old numbers are invalid:** All `v1` evaluation numbers in `evals/results/baseline_dev.{md,json}`, `evals/results/ablation_dev.{md,json}`, and `evals/results/failure_analysis_dev.md` are **invalid (v1, contaminated)** and must not be quoted.
- **Fix:** Added `_wait_prometheus_baseline` (`max_wait_s=95.0`, `poll_s=5.0`, `gateway` `error_rate <= 0.02` and `p95 <= 0.25s`, failing loudly on timeout) pre-injection and post-revert, archived `v1` snapshots to `evals/replay_v1_contaminated/`, and re-recorded all 40 scenarios.

## Dev v2 Freeze & Failure Analysis (2026-12-20)
- **Clean pinned v2 dev (`gemini-3.5-flash-lite`, n=20):** `rule_based` 0.75 (0/18 false-abst, 0 reqs), `multi_verifier` 0.60 (1/18 false-abst, 85 reqs, 7.08 req/correct), `single_agent` 0.55 (5/18 false-abst, 58 reqs, 5.27 req/correct), `multi_no_context` 0.55 (3/18 false-abst), `multi_no_verifier` 0.50 (0/18 false-abst, 0.00 unanswerable abstention), `multi_no_rerank` 0.50 (1/18 false-abst).
- **Verifier value:** Adding the verifier lifted unanswerable abstention from 0.00 to 1.00 and accuracy from 0.50 to 0.60 with only 1/18 false abstention (`s10`), whereas `single_agent` over-abstained on 5/18 answerable scenarios.
- **Faithfulness caveat:** `check_faithfulness` can fail on fabricated `source_ref` or empty evidence (now unit-tested), but checks ref existence rather than semantic entailment.
- **v1 invalidated:** `evals/results/runs_v1_contaminated/` and `failure_analysis_dev.md` are marked INVALID.
