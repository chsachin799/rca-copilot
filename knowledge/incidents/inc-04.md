---
id: inc-04
doc_type: incident
service: checkout
fault_area: memory_leak
---

# Checkout Memory Leak Triggered 503 Memory Pressure

## Summary
`checkout` logged `bounded memory leak active` (96 MB cap) and `MemoryExhaustedError` 503s while `simulated_memory_leak_bytes` spiked. Setting `memory_leak_mb: 0` recovered.
