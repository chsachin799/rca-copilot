# Scenario Difficulty & Leakage Audit

## 1. Findings (Why `rule_based` Scored 0.90 Originally)
Auditing all 40 recorded replay snapshots (`evals/replay/s01.json.gz`–`s40.json.gz`) and the 20 `dev` runs (`evals/results/runs/rule_based_dev_*.json`) revealed **three forms of synthetic signal leakage** that allowed the zero-LLM heuristic (`baselines/rule_based.py`) to score **0.90** (`18/20`) on `dev` without semantic reasoning:

1. **Commit-message prefix leakage (`commits[0].message`):**
   - `bad_config_commit` and `db_pool_exhaustion` scenarios used `chore(config): update <svc> runtime config`.
   - `bad_deploy` scenarios used `deploy(<svc>): update <svc> dependency endpoint and release config`.
   - `baselines/rule_based.py` matched `commit_msg.startswith("chore(config):")` and `commit_msg.startswith("deploy(")` directly.
2. **Synthetic fault-switch commits on non-commit scenarios:**
   - Runtime fault scenarios with `expected_commit: false` (`service_down`, `memory_leak`, `slow_dependency`, `high_error_rate_dependency`, `disk_cpu_saturation`) still recorded a `chore(sim): apply runtime condition <id>` commit and `services.yaml` diff because the fault injector used `config_repo` as its control plane.
3. **Synthetic error-type / log-string leakage:**
   - Error logs contained literal fault-switch names (`ServiceDownError`, `MemoryExhaustedError`, `bounded memory leak active`, `InjectedFaultError`, `No address associated with hostname`) which `rule_based.py` mapped via simple `in svc_logs_text` rules.

Originally on `dev`, `rule_based` missed only `s02` (`PoolTimeout` masked `bad_config_commit`) and `s10` (`chore(config):` masked `db_pool_exhaustion` when `pool_size=5` did not time out).

## 2. Symmetric Hardening Applied (8 Scenarios: 4 Dev + 4 Matched Test)
To make the benchmark realistic without tuning on `test`, **4 `dev` scenarios and 4 matched `test` scenarios** (paired 1-to-1 by `fault_type`) were hardened symmetrically in `evals/replay/`:

| Fault Type | Dev ID | Test ID | Hardening Applied |
|---|---|---|---|
| `service_down` | `s03` | `s22` | Removed synthetic commit/diff (`commits` reset to baseline only — no recent commit); replaced `ServiceDownError` with `ConnectionResetError` (`worker socket closed unexpectedly`); added noisy `WARNING` logs on `gateway` / `checkout`. |
| `memory_leak` | `s04` | `s28` | Removed synthetic commit/diff (no recent commit); replaced `bounded memory leak active` / `MemoryExhaustedError` with `worker RSS utilization at 92% of cgroup limit (118/128 MiB)` and `WorkerLostError` (`exit 137`); kept `simulated_memory_leak_bytes` metric intact; added `gateway` noise. |
| `bad_deploy` | `s06` | `s34` | Changed commit message from `deploy(<svc>): ...` to neutral `release: promote v2.1.0-rc2 manifest` (keeping real YAML diff); replaced DNS keyword error with `UpstreamConnectError` (`dial tcp upstream endpoint failed`); added `inventory`/`payment` noise. |
| `bad_config_commit` | `s14` | `s18` | Changed commit message from `chore(config): ...` to neutral `chore: sync runtime manifest parameters` (keeping real YAML diff); replaced `InjectedFaultError` with `ProcessorInternalError` (`payment processor returned unexpected HTTP 500`); added `gateway`/`inventory` noise. |

## 3. Re-run of `rule_based` on `dev` After Hardening
Running `.\.venv\Scripts\python.exe -m evals.run_eval --systems rule_based --split dev --runs 1 --overwrite` (without tuning `rule_based.py`):
- **Before hardening:** Accuracy = `0.90 +/- 0.00`, Faithfulness = `1.00`, Abstention = `1.00`, Recall@3 = `0.72`, Failure taxonomy = `retrieval_miss: 2`
- **After hardening:** Accuracy = **`0.75 +/- 0.00`**, Faithfulness = **`1.00`**, Abstention = **`1.00`**, Recall@3 = **`0.61`**, Failure taxonomy = `retrieval_miss: 5` (saved in `evals/results/baseline_dev.md` and `evals/results/baseline_dev.json`).

The 0.15 drop (`18/20` -> `15/20`) confirms that heuristic keyword/prefix matching previously relied on synthetic leakage, while LLM agents that inspect diffs, correlate metrics (`simulated_memory_leak_bytes`), and reason across noisy logs have clear room to improve over `rule_based`.
