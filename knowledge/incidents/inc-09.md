---
id: inc-09
doc_type: incident
service: gateway
fault_area: slow_dependency
---

# Distractor Errors Masked Primary Payment Slowness

## Summary
While `gateway` showed 2% distractor errors, trace correlation proved `payment` was adding 2500ms latency to every request.
