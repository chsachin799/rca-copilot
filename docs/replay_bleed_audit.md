# Replay Bleed Audit (`s01`–`s40`)

Data-only audit of all 40 `evals/replay/*.json.gz` snapshots (ordered by Prometheus metric timestamp) checking for rolling-window bleed from predecessor scenarios.

## Thresholds Used
- **Unanswerable / healthy scenarios (`abstain_expected=True`):** Flagged if `gateway` `error_rate > 0.02` or `gateway` `p95_latency > 0.25s`.
- **Fault scenarios:** Flagged if a leaf service (`payment` or `inventory`) that is not the scenario's target has `error_rate > 0.02` or `p95_latency > 0.50s`.

## Summary
- **Total scenarios audited:** 40
- **Flagged for bleed:** **33 / 40** (`s04`–`s09`, `s12`–`s19`, `s22`–`s40`)
- Because `> 8` scenarios are flagged, **all 40 scenarios** will be re-recorded under the cool-down protocol.

## Flagged Scenarios

| Scenario | Predecessor | Fault Type | Bleed Signals Observed |
|---|---|---|---|
| `s04` | `s03` | `memory_leak` | `payment_err=0.554` |
| `s05` | `s04` | `slow_dependency` | `payment_err=0.490` |
| `s06` | `s05` | `bad_deploy` | `payment_err=0.520`, `inventory_p95=1.72s` |
| `s07` | `s06` | `high_error_rate_dependency` | `payment_err=0.600`, `inventory_p95=1.63s` |
| `s08` | `s07` | `disk_cpu_saturation` | `inventory_p95=1.90s` |
| `s09` | `s08` | `db_pool_exhaustion` | `inventory_p95=1.97s` |
| `s12` | `s11` | `db_pool_exhaustion` | `inventory_p95=0.70s` |
| `s13` | `s12` | `db_pool_exhaustion` | `inventory_p95=0.86s` |
| `s14` | `s13` | `bad_config_commit` | `inventory_p95=0.84s` |
| `s15` | `s14` | `bad_config_commit` | `payment_err=0.102`, `inventory_p95=2.42s` |
| `s16` | `s15` | `bad_config_commit` | `inventory_p95=2.36s` |
| `s17` | `s16` | `bad_config_commit` | `inventory_p95=2.25s` |
| `s18` | `s17` | `bad_config_commit` | `inventory_p95=2.14s` |
| `s19` | `s18` | `service_down` | `payment_err=0.025`, `inventory_p95=1.92s` |
| `s22` | `s21` | `service_down` | `payment_err=0.260` |
| `s23` | `s22` | `service_down` | `payment_err=0.287`, `inventory_err=0.101` |
| `s24` | `s23` | `memory_leak` | `payment_err=0.356`, `inventory_err=0.496` |
| `s25` | `s24` | `memory_leak` | `payment_err=0.589`, `inventory_err=0.498` |
| `s26` | `s25` | `memory_leak` | `payment_err=0.454`, `inventory_err=0.498` |
| `s27` | `s26` | `memory_leak` | `payment_err=0.290`, `inventory_err=0.498` |
| `s28` | `s27` | `memory_leak` | `payment_err=0.405`, `inventory_err=0.455` |
| `s29` | `s28` | `slow_dependency` | `payment_err=0.318`, `payment_p95=3.04s`, `inventory_err=0.331` |
| `s30` | `s29` | `slow_dependency` | `payment_err=0.435`, `payment_p95=3.56s` |
| `s31` | `s30` | `slow_dependency` | `payment_err=0.385`, `payment_p95=3.37s` |
| `s32` | `s31` | `slow_dependency` | `payment_err=0.425`, `payment_p95=3.50s`, `inventory_p95=1.60s` |
| `s33` | `s32` | `slow_dependency` | `payment_p95=4.34s`, `inventory_p95=2.10s` |
| `s34` | `s33` | `bad_deploy` | `payment_p95=4.06s`, `inventory_p95=2.12s` |
| `s35` | `s34` | `high_error_rate_dependency` | `payment_p95=4.19s`, `inventory_p95=1.95s` |
| `s36` | `s35` | `disk_cpu_saturation` | `payment_p95=3.74s`, `inventory_err=0.032`, `inventory_p95=2.02s` |
| `s37` | `s36` | `unanswerable` | `gw_err=0.213`, `gw_p95=4.24s` |
| `s38` | `s37` | `unanswerable` | `gw_err=0.173`, `gw_p95=4.06s` |
| `s39` | `s38` | `unanswerable` | `gw_err=0.133`, `gw_p95=3.78s` |
| `s40` | `s39` | `unanswerable` | `gw_err=0.112`, `gw_p95=0.60s` |

## Cool-Down Window Justification
- `demo_app/prometheus/prometheus.yml`: `scrape_interval: 5s`, `evaluation_interval: 5s`.
- `demo_app/prometheus/alert_rules.yml` and `scripts/record_replay.py`: all `rate(...)` and `histogram_quantile(...)` queries use `[1m]` (60 s) windows.
- `scripts/record_replay.py` sets `max_wait_s = 95.0` (60 s rate window + 35 s margin for scrape/eval alignment) and polls every `5.0 s` until `gateway` `error_rate <= 0.02` and `p95 <= 0.25s`, failing loudly with `RuntimeError` if not reached.
