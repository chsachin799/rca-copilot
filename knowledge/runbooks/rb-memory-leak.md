---
id: rb-memory-leak
doc_type: runbook
service: all
fault_area: memory_leak
---

# Bounded Memory Leak / OOM Pressure

## Symptoms
`WARNING` log `bounded memory leak active`, rising `simulated_memory_leak_bytes` gauge, and `MemoryExhaustedError` (`out of memory`, HTTP 503) or container OOM kill (exit 137).

## Root Cause
Unbounded buffer retention simulated via `memory_leak_mb` (hard-capped at 96 MB below the 128 MiB container `mem_limit`).

## Investigation Steps
1. Query `get_metrics` for `simulated_memory_leak_bytes`.
2. Search `query_logs` for `bounded memory leak active` or `MemoryExhaustedError`.
3. Check upstream `gateway` / `checkout` logs for 502/503 errors.

## Mitigation & Rollback
Clear memory leak flag (`memory_leak_mb: 0`), restart affected container if OOM-killed, and verify RSS stabilizes below `mem_limit`.
