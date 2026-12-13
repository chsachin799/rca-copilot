---
id: rb-bad-deploy
doc_type: runbook
service: all
fault_area: bad_deploy
---

# Bad Deploy / Misconfigured Dependency URL

## Symptoms
HTTP 502 responses (`checkout upstream error`, `downstream request error`, or `BadDependencyError`) with DNS failure `[Errno -5] No address associated with hostname` and updated `deploy_version`.

## Root Cause
A deploy commit (`deploy(<svc>): ...`) updated `bad_dependency_url` (e.g. `http://bad-checkout:8000` or `http://bad-payment:8000`) to a non-existent host.

## Investigation Steps
1. Call `list_recent_changes` to inspect recent deploy commits and diffs.
2. Search `query_logs` for `No address associated with hostname`, `BadDependencyError`, or `target_url`.
3. Confirm `deploy_version` in logs changed at incident start.

## Mitigation & Rollback
Roll back the bad deploy commit in `config_repo` so `bad_dependency_url` is empty and `deploy_version` returns to `v1.0.0`.
