---
id: rb-disk-cpu-saturation
doc_type: runbook
service: all
fault_area: resource_saturation
---

# CPU / Disk Saturation

## Symptoms
Combined high p95 latency (`added_latency_ms` 3500-5000ms) and elevated 5xx error rate (25-30%) on a single service causing `HighLatencyP95`.

## Root Cause
Host/container CPU or disk I/O saturation degrades request processing speed and triggers timeouts/5xx errors concurrently.

## Investigation Steps
1. Check `get_metrics` for both `p95_latency` and `error_rate` on the suspected service.
2. Query `query_logs` for high `latency_ms` paired with `InjectedFaultError`.
3. Rule out `bad_config_commit` via `list_recent_changes`.

## Mitigation & Rollback
Scale capacity, shed non-critical load, clear disk/CPU hogs, and monitor p95 latency recovery below 0.8s.
