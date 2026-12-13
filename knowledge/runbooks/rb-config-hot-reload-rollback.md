---
id: rb-config-hot-reload-rollback
doc_type: runbook
service: all
fault_area: bad_config_commit
---

# Config Repo Hot-Reload & Rollback

## Symptoms
Services emit `config reloaded` with a new 7-char `config_version` SHA right before anomalies appear.

## Root Cause
`ConfigWatcher` polls `services.yaml` SHA-256 every 2s and applies changes immediately without container restart.

## Investigation Steps
1. Match `config_version` in `config reloaded` log lines against `list_recent_changes`.
2. Inspect the exact YAML diff.

## Mitigation & Rollback
Commit baseline `services.yaml` or `git revert <sha>` in `config_repo`.
