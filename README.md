# RCA Copilot

Multi-agent incident root-cause analysis system (LangGraph + custom MCP + hybrid RAG + evals + security guardrails + human approval), built to run at **$0** and under **8 GB RAM** using a replay-first workflow.

> **Status:** Phase 1A in progress (demo services, fault injector, alert webhook, and unit tests implemented; live Docker end-to-end verification pending Docker Desktop running).

## Quickstart

### Prerequisites
- Python 3.11+
- Docker Desktop / Engine (only needed for live stack in Phase 1+; replay mode runs without Docker)

### Windows (PowerShell)
```powershell
.\.venv\Scripts\Activate.ps1
.\scripts\tasks.ps1 lint
.\scripts\tasks.ps1 test

# Phase 1A live fault-injection workflow (requires Docker Desktop running)
.\scripts\tasks.ps1 up-core
.\.venv\Scripts\python.exe scripts\loadgen.py --duration 120 --concurrency 5
.\scripts\tasks.ps1 inject -Scenario s01
.\scripts\tasks.ps1 revert -Scenario s01
.\scripts\tasks.ps1 down-core
```

### Linux / macOS / Git Bash (`make`)
```bash
make lint
make test
```

### Available Targets (`Makefile` & `scripts/tasks.ps1`)
| Target | Purpose |
|---|---|
| `lint` | Run `ruff check .` |
| `test` | Run `pytest -q` |
| `up-core` | Start lightweight core stack (`docker-compose.core.yml`) |
| `down-core` | Stop core stack |
| `inject` | Inject a fault scenario (Phase 1) |
| `revert` | Revert an injected fault scenario (Phase 1) |
| `record` | Record live incident snapshot into `evals/replay/` (Phase 1) |
| `eval-replay` | Run offline replay evaluation (Phase 3) |
| `ui` | Launch Streamlit UI (Phase 6) |
| `demo` | Launch replay-only demo (Phase 6) |

## Cost: $0
Every component uses open-source software or no-credit-card free tiers (configurable in `config/limits.yaml`):
- **LLMs:** Groq & Google AI Studio (Gemini) free tiers (plus OpenRouter `:free`, Cerebras, NVIDIA NIM planned as failovers) with on-disk caching.
- **Tracing:** Local JSONL files (primary) + optional Langfuse Cloud Hobby for showcase demos only.
- **Vector DB & App DB:** Local Postgres + `pgvector` in Docker + `rank_bm25`.
- **Logs & Metrics:** JSONL logs queried via DuckDB + Prometheus.
- **CI & Demo Hosting:** GitHub Actions (cached replay only) + Streamlit Community Cloud (replay-only precomputed outputs).
