---
id: inc-03
doc_type: incident
service: payment
fault_area: service_down
---

# Payment Service Crash Outage

## Summary
`payment` returned 503 `ServiceDownError` on `/health` and `/charge`, cascading as 502s in `checkout` and `gateway`. Clearing crash state restored traffic.
