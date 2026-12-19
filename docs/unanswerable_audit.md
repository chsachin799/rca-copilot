# Unanswerable Scenarios Data Audit (`s37`–`s40`)

Data-only audit comparing `fault_injection/scenarios/s{37..40}.yaml` against `evals/replay/s{37..40}.json.gz` (logs, metrics, alerts). No agent outputs or test scores were inspected.

## Summary Table

| Scenario | Split | YAML `expected_root_cause` | Replay Logs | Replay Metrics (`gateway` / `checkout` / `payment`) | Replay Alerts | Label Consistent with Data? | Likely Cause |
|---|---|---|---|---|---|---|---|
| `s37` | `dev` | Healthy 200 OK traffic, no recent config changes | All `INFO` (0 errors) | `err`: 21.3% / 20.6% / 1.0%; `p95`: 4.24s / 4.21s / 4.20s | `0` | **No** (metrics show high error rate & ~4.2s p95) | **Leftover load / Prometheus rolling-window bleed** from prior scenario |
| `s38` | `dev` | Telemetry gap: no error logs or latency spike in service metrics | All `INFO` (0 errors) | `err`: 17.3% / 16.3% / 0.8%; `p95`: 4.06s / 4.00s / 3.92s | `0` | **No** (metrics show ~17% error rate & ~4.0s p95) | **Leftover load / Prometheus rolling-window bleed** from prior scenario |
| `s39` | `test` | Upstream client disconnects, zero backend 5xx logs or config diffs | All `INFO` (0 errors) | `err`: 13.3% / 12.7% / 0.6%; `p95`: 3.78s / 3.72s / 3.55s | `0` | **No** (metrics show ~13% error rate & ~3.7s p95) | **Leftover load / Prometheus rolling-window bleed** from prior scenario |
| `s40` | `test` | External network jitter not captured in logs, pool metrics, or config | All `INFO` (0 errors) | `err`: 11.2% / 10.7% / 0.4%; `p95`: 0.60s / 0.49s / 0.02s | `0` | **No** (metrics still show ~11% error rate) | **Leftover load / Prometheus rolling-window bleed** from prior scenario |

## Evidence of Leftover Load / Rolling-Window Bleed

The replay snapshots were recorded sequentially ~5.5 seconds apart (`1797184119` → `1797184124` → `1797184130` → `1797184136`), and `gateway` metrics decay monotonically across them:
- **Error rate:** `21.3%` (`s37`) → `17.3%` (`s38`) → `13.3%` (`s39`) → `11.2%` (`s40`)
- **p95 latency:** `4.24s` (`s37`) → `4.06s` (`s38`) → `3.78s` (`s39`) → `0.60s` (`s40`)

While the application logs (`INFO` only) and alerts (`0`) are clean and consistent with the YAML descriptions, Prometheus `rate()` / `histogram_quantile()` queries were still reflecting leftover errors and latency from the preceding fault-injected scenarios when `s37`–`s40` were recorded.
