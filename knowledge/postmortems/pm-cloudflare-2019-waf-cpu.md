---
id: pm-cloudflare-2019-waf-cpu
doc_type: postmortem
service: all
fault_area: resource_saturation
source_url: https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/
---

# Cloudflare July 2019 WAF Regex CPU Exhaustion Postmortem

## Source
https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/

## Summary
Paraphrased summary: A single WAF rule update introduced catastrophic regex backtracking, pinning edge CPU cores at 100% and causing global HTTP 502 errors. Rolling back the config deploy immediately restored CPU and traffic, showing the importance of inspecting recent config commits alongside CPU/latency spikes.
