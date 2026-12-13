---
id: rb-prometheus-alert-triage
doc_type: runbook
service: all
fault_area: resource_saturation
---

# Prometheus HighErrorRate & HighLatencyP95 Triage

## Symptoms
Alertmanager delivers `HighErrorRate` (>10% 5xx for 30s) or `HighLatencyP95` (>0.8s for 30s) to `/webhook/alert`.

## Root Cause
Cascading errors or latency across `gateway -> checkout -> payment/inventory`.

## Investigation Steps
1. Call `list_alerts` to read alertname and labels.
2. Always trace down to the deepest failing/slow service rather than stopping at `gateway`.

## Mitigation & Rollback
Follow the runbook matching the deepest root-cause service and error signature.
