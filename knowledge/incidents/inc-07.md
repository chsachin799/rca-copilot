---
id: inc-07
doc_type: incident
service: payment
fault_area: dependency_errors
---

# Payment 50% Error Injection Outage

## Summary
`payment` threw `InjectedFaultError` on 50% of `/charge` calls, causing `checkout` to fail with 502 `Downstream payment/inventory failure`.
