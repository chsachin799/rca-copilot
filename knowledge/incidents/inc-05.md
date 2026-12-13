---
id: inc-05
doc_type: incident
service: inventory
fault_area: slow_dependency
---

# Inventory Slow Latency Cascade

## Summary
`inventory` added 1500ms latency on `/reserve`, pushing `checkout` and `gateway` p95 latency above 1.7s and firing `HighLatencyP95`.
