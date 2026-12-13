---
id: rb-inventory-latency-spikes
doc_type: runbook
service: inventory
fault_area: slow_dependency
---

# Inventory /reserve Latency Spike

## Symptoms
`inventory` `/reserve` latency exceeds 1s, stalling `checkout` `asyncio.gather` and firing `HighLatencyP95`.

## Root Cause
Slow dependency or lock contention in `inventory` service.

## Investigation Steps
1. Check `get_traces` for traces with `inventory` and `duration_ms > 800`.
2. Compare `inventory` `latency_ms` against `payment` `latency_ms`.

## Mitigation & Rollback
Eliminate latency bottleneck in `inventory` and verify p95 returns under 0.3s.
