---
id: pm-github-2018-mysql
doc_type: postmortem
service: all
fault_area: slow_dependency
source_url: https://github.blog/news-insights/company-news/oct21-post-incident-analysis/
---

# GitHub Oct 2018 MySQL Partition & Replication Lag Postmortem

## Source
https://github.blog/news-insights/company-news/oct21-post-incident-analysis/

## Summary
Paraphrased summary: A brief network partition between US East Coast hubs split database clusters, prompting automated failover that introduced replication lag and stale/failed reads across dependent services. Recovery required reconciling divergent writes safely rather than blind restarts, highlighting why trace correlation and careful change verification prevent cascading failures.
