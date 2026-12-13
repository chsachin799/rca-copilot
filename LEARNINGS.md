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
