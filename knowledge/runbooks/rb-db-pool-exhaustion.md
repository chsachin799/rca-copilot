---
id: rb-db-pool-exhaustion
doc_type: runbook
service: checkout
fault_area: db_pool_exhaustion
---

# DB Connection Pool Exhaustion

## Symptoms
HighErrorRate (503) and HighLatencyP95 on checkout with `db pool exhausted: couldn't get a connection after 0.35 sec` / `PoolTimeout`.

## Root Cause
`services.checkout.pool_size` reduced to 1-5 in `services.yaml` while concurrent checkout traffic runs `pg_sleep(0.2)` against PostgreSQL.

## Investigation Steps
1. Query `checkout` ERROR logs for `db pool exhausted` or `PoolTimeout`.
2. Inspect `list_recent_changes` for reductions to `pool_size`.
3. Verify `gateway` 503/502 errors correlate via `trace_id` to `checkout`.

## Mitigation & Rollback
Restore `pool_size` to >=10 in `demo_app/config_repo/services.yaml` and commit; `ConfigWatcher` hot-reloads within 2s.
