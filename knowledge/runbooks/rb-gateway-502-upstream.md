---
id: rb-gateway-502-upstream
doc_type: runbook
service: gateway
fault_area: bad_deploy
---

# Gateway 502 Bad Gateway Triage

## Symptoms
`gateway` logs `checkout upstream error` and returns 502 Bad Gateway on `/checkout`.

## Root Cause
`gateway` cannot connect to `CHECKOUT_URL` because `bad_dependency_url` is invalid or `checkout` is down.

## Investigation Steps
1. Check `gateway` ERROR logs for `target_url` and DNS/connection errors.
2. Check `checkout` `/health` and recent `list_recent_changes` commits.

## Mitigation & Rollback
Fix `CHECKOUT_URL` / revert `bad_dependency_url` or restore `checkout` service.
