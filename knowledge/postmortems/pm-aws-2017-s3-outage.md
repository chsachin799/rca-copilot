---
id: pm-aws-2017-s3-outage
doc_type: postmortem
service: all
fault_area: bad_config_commit
source_url: https://aws.amazon.com/message/41926/
---

# AWS Feb 2017 S3 Billing Subsystem Bad Input Postmortem

## Source
https://aws.amazon.com/message/41926/

## Summary
Paraphrased summary: During routine debugging, an operator command with an unintended parameter removed a larger set of servers than planned from the S3 index subsystem, causing cascading lookup failures and slow recovery. Strict input validation, scoped blast radius, and human approval gates before write actions mitigate such incidents.
