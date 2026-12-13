---
id: rb-container-oom-recovery
doc_type: runbook
service: all
fault_area: memory_leak
---

# Container OOM & 128 MiB Budget Recovery

## Symptoms
Container memory approaches 128 MiB `mem_limit` or restarts with OOM kill; `simulated_memory_leak_bytes` spikes.

## Root Cause
`BoundedMemoryLeaker` allocated up to `MAX_MEMORY_LEAK_MB = 96` MB.

## Investigation Steps
1. Query `simulated_memory_leak_bytes` metric.
2. Inspect WARNING logs for `bounded memory leak active`.

## Mitigation & Rollback
Revert `memory_leak_mb` to 0; Docker `restart: unless-stopped` recovers restarted containers automatically.
