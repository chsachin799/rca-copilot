---
id: rb-high-error-rate-dependency
doc_type: runbook
service: all
fault_area: dependency_errors
---

# High Error Rate from Downstream Dependency

## Symptoms
`HighErrorRate` (>10%) alert firing on `gateway` and `checkout`, while `payment` or `inventory` logs `InjectedFaultError` (HTTP 500).

## Root Cause
A downstream dependency (`payment` or `inventory`) is returning high 5xx error rates (`error_rate: 0.45-0.5`), causing upstream `checkout` 502s.

## Investigation Steps
1. Query `get_metrics` for `error_rate` and `http_request_errors_total` by `service` and `error_type`.
2. Inspect `get_traces` where `has_error=true` to locate the deepest failing service.
3. Search `query_logs` at `level=ERROR` on the leaf service.

## Mitigation & Rollback
Mitigate errors in the failing downstream dependency, enable retries/circuit breaking, and verify upstream 502s drop to zero.
