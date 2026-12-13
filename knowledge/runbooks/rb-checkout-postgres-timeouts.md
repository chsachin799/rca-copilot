---
id: rb-checkout-postgres-timeouts
doc_type: runbook
service: checkout
fault_area: db_pool_exhaustion
---

# Checkout PostgreSQL Pool Timeouts

## Symptoms
`checkout` fails `/process` with HTTP 503 `DB PoolTimeout` after 0.35s.

## Root Cause
`psycopg_pool.ConnectionPool` `max_size` (`pool_size`) is too small for concurrent `/process` queries (`pg_sleep(0.2)`).

## Investigation Steps
1. Filter `checkout` logs for `pool_size` and `PoolTimeout`.
2. Check `list_recent_changes` for `services.checkout.pool_size` edits.

## Mitigation & Rollback
Increase `services.checkout.pool_size` to >=10 and verify `ok` throughput recovers.
