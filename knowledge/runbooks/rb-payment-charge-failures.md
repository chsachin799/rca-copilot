---
id: rb-payment-charge-failures
doc_type: runbook
service: payment
fault_area: dependency_errors
---

# Payment /charge 5xx Spike

## Symptoms
`payment` returns 500/503 on `/charge`, causing `checkout` to return 502 `Downstream payment/inventory failure`.

## Root Cause
Internal `payment` error rate, crash flag, or saturation.

## Investigation Steps
1. Query `payment` ERROR logs and `http_request_errors_total`.
2. Correlate `trace_id` between `checkout` 502s and `payment` 500s.

## Mitigation & Rollback
Fix `payment` fault condition or fail over payment processor.
