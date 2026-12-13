---
id: inc-02
doc_type: incident
service: checkout
fault_area: bad_config_commit
---

# Bad Config Commit Added Error Rate and Shrunk Pool

## Summary
A config commit altered both `pool_size: 1` and `error_rate: 0.1` on `checkout`. `list_recent_changes` showed the exact YAML diff; rollback restored service.
