---
id: rb-insufficient-evidence
doc_type: runbook
service: unknown
fault_area: unknown
---

# Insufficient Evidence / Abstention Protocol

## Symptoms
Alert triggered (`HighErrorRate` or `HighLatencyP95`), but service logs show only healthy HTTP 200 requests, normal metrics, and no suspicious commits.

## Root Cause
Transient external network blip, Prometheus scrape gap, or client-side disconnect outside monitored backend services.

## Investigation Steps
1. Run `query_logs` at `level=ERROR` across `all` services.
2. Inspect `get_metrics` for error rate and p95 latency anomalies.
3. Check `list_recent_changes` for any diff matching the alert window.
4. If no service error, latency anomaly, or config diff exists, ABSTAIN.

## Mitigation & Rollback
Abstain (`abstained: true`, `category: unknown`), list all checked sources, and request external ingress/LB telemetry.
