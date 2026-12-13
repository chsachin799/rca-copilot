---
id: rb-service-down
doc_type: runbook
service: all
fault_area: service_down
---

# Service Down / Crash Loop

## Symptoms
HTTP 503 responses with `ServiceDownError` / `service down: simulated crash active` and `/health` returning 503 `{"status": "down"}`.

## Root Cause
Target service process crashed or `crash: true` switch activated; upstream callers (`gateway` or `checkout`) log 502/503 downstream failures.

## Investigation Steps
1. Check `query_logs` for `ServiceDownError` or `service down` on leaf services (`payment`, `inventory`, `checkout`, `gateway`).
2. Use `get_traces` to verify whether upstream 502s originate from a specific downstream service.
3. Check `list_recent_changes` to rule out a bad deploy.

## Mitigation & Rollback
Recover the crashed service (clear `crash: false` or restart container) and confirm `/health` returns 200.
