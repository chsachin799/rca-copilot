---
id: inc-06
doc_type: incident
service: gateway
fault_area: bad_deploy
---

# Gateway Bad Deploy Pointed to Invalid Checkout Host

## Summary
A deploy commit set `bad_dependency_url: http://bad-checkout:8000` on `gateway`, causing DNS failures `[Errno -5] No address associated with hostname` and 502s.
