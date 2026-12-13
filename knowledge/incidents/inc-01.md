---
id: inc-01
doc_type: incident
service: checkout
fault_area: db_pool_exhaustion
---

# Checkout DB Pool Exhausted After Pool Size Change

## Summary
Checkout `pool_size` was reduced to 1 (`config_version` changed), causing `PoolTimeout` 503s under 5-worker load. Reverting `pool_size` to 10 resolved errors immediately.
