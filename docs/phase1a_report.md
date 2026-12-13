# Phase 1A End-to-End Verification Report

## Summary
Scenario `s01` (`db_pool_exhaustion` on `checkout`, reducing `pool_size` from `10` to `1`) was verified end-to-end against the live `docker-compose.core.yml` stack:
1. Started core stack via `.\scripts\tasks.ps1 up-core` (`e5e97e3` initial config commit).
2. Generated steady concurrent traffic via `scripts/loadgen.py --duration 120 --concurrency 5` (`Load finished: ok=950 err=307`).
3. Injected `s01` (`.\scripts\tasks.ps1 inject -Scenario s01`, commit `318be23`): `checkout` hot-reloaded config within ~1s (`"config reloaded"` with `config_version: "318be23"`, `pool_size: 1`) and logged `"db pool exhausted: couldn't get a connection after 0.35 sec"` (`status_code: 503`).
4. Prometheus (`for: 30s`) fired `HighErrorRate` (`critical`) and `HighLatencyP95` (`warning`) on `checkout` and `gateway`; Alertmanager delivered 4 webhook alerts to `api` (`data/alerts/`).
5. Reverted `s01` (`.\scripts\tasks.ps1 revert -Scenario s01`, commit `d537dad`): `checkout` reloaded `pool_size: 10`, and subsequent verification traffic completed cleanly (`Load finished: ok=76 err=0`).

## `docker stats --no-stream`
Total memory usage across all 8 running containers: **~304.4 MiB** (container `mem_limit` sum: **1,216 MiB**, well within the <2 GB budget).

```text
CONTAINER ID   NAME               CPU %     MEM USAGE / LIMIT   MEM %     NET I/O           BLOCK I/O         PIDS
f77be42ed0f7   rca-prometheus     0.43%     20.07MiB / 192MiB   10.45%    369kB / 49.8kB    8.19kB / 69.6kB   9
3136a8085f2f   rca-gateway        8.91%     41.29MiB / 128MiB   32.25%    796kB / 902kB     32.8kB / 524kB    4
e2d54b28a1a5   rca-checkout       11.44%    49.43MiB / 128MiB   38.62%    1.18MB / 1.34MB   1.45MB / 618kB    11
752f9d6f2651   rca-alertmanager   0.14%     44.26MiB / 64MiB    69.15%    7.51kB / 7.14kB   31.7MB / 0B       9
46eb16f87657   rca-postgres       0.95%     37.23MiB / 256MiB   14.54%    275kB / 305kB     1.69MB / 65MB     7
8198afc2f694   rca-payment        2.35%     38MiB / 128MiB      29.68%    294kB / 310kB     0B / 516kB        1
91a15bb9ec3c   rca-inventory      2.38%     40.91MiB / 128MiB   31.96%    292kB / 310kB     21.2MB / 524kB    1
2aa5dd17f6a2   rca-api            0.20%     33.25MiB / 192MiB   17.32%    8.76kB / 3.17kB   0B / 160kB        1
```

## Saved Alert JSON (`data/alerts/alert-20261213T173008Z-badb4a.json`)
```json
{
  "alert_id": "alert-20261213T173008Z-badb4a",
  "received_at": "2026-12-13T17:30:08.857922+00:00",
  "payload": {
    "receiver": "rca-webhook",
    "status": "firing",
    "alerts": [
      {
        "status": "firing",
        "labels": {
          "alertname": "HighErrorRate",
          "service": "checkout",
          "severity": "critical"
        },
        "annotations": {
          "description": "Error rate exceeded 10% for 30s on service checkout",
          "summary": "High 5xx error rate on checkout"
        },
        "startsAt": "2026-12-13T17:30:03.803Z",
        "endsAt": "0001-01-01T00:00:00Z",
        "generatorURL": "http://f77be42ed0f7:9090/graph?g0.expr=%28sum+by+%28service%29+%28rate%28http_request_errors_total%5B1m%5D%29%29+%2F+clamp_min%28sum+by+%28service%29+%28rate%28http_requests_total%5B1m%5D%29%29%2C+0.001%29%29+%3E+0.1&g0.tab=1",
        "fingerprint": "7d2d332feada5c59"
      }
    ],
    "groupLabels": {
      "alertname": "HighErrorRate",
      "service": "checkout"
    },
    "commonLabels": {
      "alertname": "HighErrorRate",
      "service": "checkout",
      "severity": "critical"
    },
    "commonAnnotations": {
      "description": "Error rate exceeded 10% for 30s on service checkout",
      "summary": "High 5xx error rate on checkout"
    },
    "externalURL": "http://752f9d6f2651:9093",
    "version": "4",
    "groupKey": "{}:{alertname=\"HighErrorRate\", service=\"checkout\"}",
    "truncatedAlerts": 0
  }
}
```

## Git State at Verification Time
### `git log --oneline`
```text
5ae6c2d feat(phase-1a): add demo services, alert webhook, injector, and unit tests (Docker E2E pending)
e1cb828 docs: record GitHub repo URL in PROJECT_STATE.md
672548d chore(phase-0): scaffold repo, frozen interface stubs, PowerShell runner, CI, and contract tests
```

### `git status`
```text
On branch main
Your branch is up to date with 'origin/main'.

Changes not staged for commit:
	modified:   PROJECT_STATE.md
	modified:   README.md

Untracked files:
	download
	fault_injection/scenarios/s02.yaml .. s33.yaml
```
(Verified `demo_app/config_repo/`, `data/`, `logs/`, and `.env` remain gitignored.)

## Phase 1A "Done when" Checklist
- [x] `demo_app/services/{gateway,checkout,payment,inventory}` emit structured JSONL logs (20 MB rotation cap, named Docker volume `rcalogs`), expose Prometheus metrics, and propagate `X-Trace-Id` across `gateway -> checkout -> payment/inventory -> postgres`.
- [x] Fault switches read from `demo_app/config_repo/services.yaml` (`pool_size`, `added_latency_ms`, `error_rate` implemented; Phase 1B switches stubbed with `TODO`); SHA-256 content-hash hot-reload polls every 2s and logs `"config reloaded"` with git commit SHA.
- [x] No nested `.git` tracked in outer repo (`demo_app/config_repo/` gitignored and initialized idempotently via `scripts/init_config_repo.py`).
- [x] `docker-compose.core.yml` runs services + Postgres + Prometheus + Alertmanager + webhook `api/` with `mem_limit` on every container (~304.4 MiB live total, <2 GB budget).
- [x] `fault_injection/injector.py` injects and reverts `s01` with real commits in `demo_app/config_repo/` and writes run records to `data/runs/s01.json`.
- [x] End-to-end `s01` proven: `up-core` -> `loadgen.py` -> `inject s01` -> pool exhaustion errors in logs -> Prometheus alert fires -> Alertmanager webhook saves alert JSON in `data/alerts/` -> `revert s01` -> normal recovery (`ok=76 err=0`).
- [x] Offline unit tests (`tests/test_phase1a.py`) + `ruff check .` + `pytest -q` pass (`8 passed`).
- [x] `PROJECT_STATE.md`, `LEARNINGS.md`, `README.md`, and `docs/phase1a_report.md` updated.
