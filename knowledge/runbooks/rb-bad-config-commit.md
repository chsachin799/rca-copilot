---
id: rb-bad-config-commit
doc_type: runbook
service: all
fault_area: bad_config_commit
---

# Bad Configuration Commit

## Symptoms
Sudden 5xx errors (`InjectedFaultError`) or latency spikes immediately following a `services.yaml` commit (`config_version` changed).

## Root Cause
A recent commit in `config_repo/services.yaml` introduced invalid `error_rate`, `added_latency_ms`, or undersized `pool_size`.

## Investigation Steps
1. Call `list_recent_changes` and inspect the unified diff of the latest commit.
2. Compare `config_version` in error logs against the commit SHA.
3. Confirm metrics spike starts right after the config reload timestamp.

## Mitigation & Rollback
Revert the offending commit in `config_repo` and wait 2 seconds for `ConfigWatcher` content-hash reload.
