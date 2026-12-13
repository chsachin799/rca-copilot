---
id: rb-slow-dependency
doc_type: runbook
service: all
fault_area: slow_dependency
---

# Slow Downstream Dependency

## Symptoms
`HighLatencyP95` (>0.8s) alert firing with `request completed` INFO/ERROR latencies matching `added_latency_ms` on `payment`, `inventory`, or `checkout`.

## Root Cause
Downstream service latency increased (`added_latency_ms` 1200-3500ms), inflating end-to-end `gateway` and `checkout` p95 latency.

## Investigation Steps
1. Query `get_metrics` with `p95_latency` across all services to find the deepest slow hop.
2. Call `get_traces` with `min_duration_ms=800` to trace latency propagation.
3. Check `query_logs` for `latency_ms` per service.

## Mitigation & Rollback
Remove artificial latency or fix slow downstream query/endpoint; set upstream timeouts and circuit breakers appropriately.
