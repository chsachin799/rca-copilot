# 8 GB RAM PATCH: paste this right AFTER the master prompt

**Hardware constraint:** my laptop has only **8 GB RAM** (no GPU). Everything below **overrides** the conflicting parts of the master prompt (sections 2, 4 and Phases 0-2). All other rules, phases, evals, security and honesty requirements stay the same.

## A. Hard resource budget

- The whole **live stack must stay under ~2 GB RAM**. Set `mem_limit` on every container in compose and show me a `docker stats` snapshot at the end of Phase 1.
- **No local LLMs, no GPU.** All LLM calls go through APIs. Add a **cost guard** in `llm.py`: a configurable max spend per eval run (`MAX_USD_PER_RUN`) that aborts when exceeded, and cache identical LLM calls on disk during dev.
- **Replay-first development.** Run the live stack only to *record* incident snapshots (logs, metrics, alert, commit history per scenario) into `evals/replay/`. All agent development and evals then run in **replay mode with the docker stack OFF**. This is the main workflow, not an afterthought.
- Evals run **sequentially**, one scenario at a time, no heavy parallelism.
- Makefile targets split by weight: `make up-core` (demo app + db only), `make record SCENARIO=...`, `make eval-replay`, `make ui`. Never start everything at once by default.

## B. Replacements for heavy components

| Master prompt | Use instead (8 GB friendly) |
|---|---|
| OpenTelemetry Demo / Online Boutique | **Custom mini demo app**: 3-4 small FastAPI services (`gateway`, `checkout`, `payment`, `inventory`) + one small Postgres. Each service has fault switches controlled by a config file/env (pool size, added latency, error rate, crash, bounded memory leak, bad dependency URL). |
| Loki + Grafana | **No Loki/Grafana.** Services write structured **JSON-lines logs** to a shared volume. `observability-mcp` queries them via **DuckDB** (fast, embedded, low RAM). Grafana is optional and off by default. |
| Prometheus | Keep **Prometheus only** (about 100 MB) with `prometheus_client` metrics in each service, plus one alert rule set (error rate, latency, restarts). Alertmanager -> FastAPI webhook. |
| Qdrant | **pgvector in the existing Postgres** + `rank_bm25` in-process for the BM25 half. |
| Self-hosted Langfuse (needs ClickHouse, Redis, S3, etc.) | **Langfuse Cloud free tier** (check current limits) OR **Arize Phoenix** local single container. Pick one after checking feasibility and tell me. Add a fallback: write traces as JSONL so evals never depend on the tracing backend. |
| Cross-encoder reranker | Small model (e.g., MiniLM-class cross-encoder, CPU) loaded lazily, with a config flag to use an API reranker or disable it. Report the ablation either way. |
| Embeddings | Small CPU model (e.g., MiniLM-class) or an API embedding model, configurable. Cache embeddings to disk. |
| Memory-leak fault | Must be **bounded** (container `mem_limit` + a hard cap in code) so it can never freeze my machine. The container getting OOM-killed is the intended, safe signal. |

Approximate live budget (verify with `docker stats`, do not trust my estimate): 4 services ~80 MB each, Postgres ~150 MB, Prometheus ~100 MB, API + LangGraph ~300 MB, Streamlit ~200 MB.

## C. Faults and scenarios (adjusted to the custom app)

- Keep the **8 fault types and 40 scenarios + 3-5 unanswerable ones** from the master prompt, implemented through the custom app's fault switches.
- The **config git repo** stays: the app reads its config from a local git repo; "bad config commit" faults create real commits. Change Agent uses **GitHub MCP against a real (private) repo `rca-demo-config`**, with a **local-git MCP/tool fallback** if GitHub access is a problem.
- Include **distractor scenarios** (harmless recent commit, noisy unrelated service) as before.
- Be honest in the README: faults are synthetic and the app is small. Frame it as a deliberate, reproducible testbed with known ground truth, built under resource constraints.

## D. Updated repo changes

```
demo_app/
  services/{gateway,checkout,payment,inventory}/   # tiny FastAPI apps with fault switches
  docker-compose.core.yml                          # app + postgres + prometheus only
  config_repo/                                     # local git repo used as config source
mcp_servers/observability_mcp/                     # reads JSONL logs via DuckDB + Prometheus HTTP API
```

Remove `loki`, `grafana`, `qdrant` and self-hosted `langfuse` from compose.

## E. Revised Phase 1 "Done when"

- `make up-core` starts in under 90 seconds and stays under the ~2 GB budget (show `docker stats`).
- `make inject SCENARIO=s01` causes a visible fault, the Prometheus alert fires, the webhook receives it, ground truth is saved, `make revert` restores the system.
- `make record SCENARIO=s01` saves a replay snapshot, and `make eval-replay` can run on it **with the stack stopped**.

## F. Revised Phase 2 note

`observability-mcp` tools (`query_logs`, `get_metrics`, `get_traces`, `list_alerts`) must work in **two backends behind the same interface**: live (DuckDB over JSONL + Prometheus API) and replay (reads the recorded snapshot). Tools behave identically, so agents never know the difference. Traces: if distributed tracing is too heavy, implement `get_traces` as request-ID correlation across the JSONL logs (each log line carries `trace_id`) and say so in the README.

## G. Start instruction

Start with **Phase 0 only**, now using this patch. Give me the plan summary, the Langfuse-vs-Phoenix decision, and assumptions first.
