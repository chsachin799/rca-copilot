---
id: pm-slack-2021-transit-gateway
doc_type: postmortem
service: all
fault_area: db_pool_exhaustion
source_url: https://slack.engineering/slacks-outage-on-january-4th-2021/
---

# Slack Jan 2021 Connection Saturation & Thundering Herd Postmortem

## Source
https://slack.engineering/slacks-outage-on-january-4th-2021/

## Summary
Paraphrased summary: Rapid morning traffic surge saturated network/connection pools and overloaded Vitess/database backends as retries amplified queuing latency. Shedding load and expanding pool/network capacity stabilized latency, underscoring why small connection pools amplify timeouts under concurrent load.
