"""Record live incident snapshots (logs, Prometheus metrics, alerts, commits, ground truth)
into compressed evals/replay/<scenario_id>.json.gz files.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from evals.replay_loader import DEFAULT_REPLAY_DIR
from fault_injection.injector import (
    DEFAULT_CONFIG_REPO,
    SCENARIOS_DIR,
    inject_scenario,
    load_scenario,
    revert_scenario,
)
from scripts.loadgen import run_load

SERVICES = ("gateway", "checkout", "payment", "inventory")
PROM_URL = "http://localhost:9090"
API_URL = "http://localhost:8080"
GATEWAY_URL = "http://localhost:8000"


def _prom_query(client: httpx.Client, promql: str) -> list[dict[str, Any]]:
    try:
        resp = client.get(f"{PROM_URL}/api/v1/query", params={"query": promql}, timeout=5.0)
        resp.raise_for_status()
        data = resp.json()
        if data.get("status") == "success":
            return list(data.get("data", {}).get("result") or [])
    except Exception:  # noqa: BLE001
        return []
    return []


def _collect_metrics(client: httpx.Client) -> dict[str, Any]:
    queries = {
        "error_rate_by_service": (
            "sum by (service) (rate(http_request_errors_total[1m])) "
            "/ clamp_min(sum by (service) (rate(http_requests_total[1m])), 0.001)"
        ),
        "request_rate_by_service": "sum by (service) (rate(http_requests_total[1m]))",
        "p95_latency_seconds_by_service": (
            "histogram_quantile(0.95, "
            "sum by (service, le) (rate(http_request_duration_seconds_bucket[1m])))"
        ),
        "http_requests_total": "sum by (service, status) (http_requests_total)",
        "http_request_errors_total": "sum by (service, error_type) (http_request_errors_total)",
        "simulated_memory_leak_bytes": "simulated_memory_leak_bytes",
    }
    return {name: _prom_query(client, expr) for name, expr in queries.items()}


def _collect_alert(
    client: httpx.Client,
    scenario: dict[str, Any],
    window_start: datetime,
) -> dict[str, Any]:
    affected = scenario.get("affected_service") or scenario["service"]
    expected_alert = scenario["alert_name"]

    # Prefer real Alertmanager webhook alert during this window (skip for abstain scenarios)
    if not scenario.get("abstain_expected"):
        try:
            resp = client.get(f"{API_URL}/alerts", timeout=5.0)
            if resp.status_code == 200:
                for item in resp.json().get("alerts") or []:
                    rec_ts = datetime.fromisoformat(item["received_at"])
                    payload = item.get("payload", {})
                    labels = payload.get("commonLabels", {})
                    if (
                        rec_ts >= window_start
                        and payload.get("status") == "firing"
                        and labels.get("alertname") == expected_alert
                        and labels.get("service") == affected
                    ):
                        return item
        except Exception:  # noqa: BLE001
            pass

    # Fallback: read live Prometheus rule/alert evaluation state and normalize to webhook shape
    live_prom_alerts: list[dict[str, Any]] = []
    try:
        r = client.get(f"{PROM_URL}/api/v1/alerts", timeout=5.0)
        if r.status_code == 200:
            live_prom_alerts = r.json().get("data", {}).get("alerts") or []
    except Exception:  # noqa: BLE001
        pass

    matched = [
        a
        for a in live_prom_alerts
        if a.get("labels", {}).get("alertname") == expected_alert
        and (affected == "unknown" or a.get("labels", {}).get("service") == affected)
    ]
    sev = "warning" if expected_alert == "HighLatencyP95" else "critical"
    return {
        "alert_id": f"replay-{scenario['id']}-{window_start.strftime('%Y%m%dT%H%M%SZ')}",
        "received_at": datetime.now(UTC).isoformat(),
        "source": "prometheus_live_eval" if matched else "scenario_trigger",
        "prometheus_live_alerts": matched,
        "payload": {
            "receiver": "rca-webhook",
            "status": "firing",
            "alerts": [
                {
                    "status": "firing",
                    "labels": {
                        "alertname": expected_alert,
                        "service": affected,
                        "severity": sev,
                    },
                    "annotations": {
                        "summary": f"{expected_alert} triggered on {affected}",
                    },
                    "startsAt": window_start.isoformat(),
                }
            ],
            "groupLabels": {"alertname": expected_alert, "service": affected},
            "commonLabels": {
                "alertname": expected_alert,
                "service": affected,
                "severity": sev,
            },
        },
    }


def _collect_commits(
    config_repo: Path,
    include_latest_diff: bool,
    baseline_only: bool = False,
) -> list[dict[str, Any]]:
    if baseline_only:
        return [
            {
                "sha": "e5e97e3",
                "timestamp": datetime.now(UTC).isoformat(),
                "message": "chore(config): initial baseline services.yaml",
            }
        ]
    fmt = "%h%x1f%cI%x1f%s"
    res = subprocess.run(
        ["git", "log", "-n", "5", f"--pretty=format:{fmt}"],
        cwd=config_repo,
        check=True,
        capture_output=True,
        text=True,
    )
    commits: list[dict[str, Any]] = []
    for idx, line in enumerate(res.stdout.splitlines()):
        parts = line.split("\x1f", 2)
        if len(parts) != 3:
            continue
        sha, ts, msg = parts
        entry: dict[str, Any] = {"sha": sha, "timestamp": ts, "message": msg}
        if idx == 0 and include_latest_diff:
            diff_res = subprocess.run(
                ["git", "show", "--format=", "--unified=2", sha],
                cwd=config_repo,
                check=False,
                capture_output=True,
                text=True,
            )
            entry["diff"] = diff_res.stdout.strip()[:2000]
        commits.append(entry)
    return commits


def _read_all_service_logs(
    window_start: datetime,
    window_end: datetime,
    max_lines: int = 80,
) -> dict[str, list[dict[str, Any]]]:
    """Read and window-filter JSONL logs for all 4 services in a single container exec."""
    py_script = (
        "import json; from pathlib import Path; "
        "svcs=('gateway','checkout','payment','inventory'); "
        "lines=lambda s: Path(f'/var/log/rca/{s}.jsonl').read_text(encoding='utf-8').splitlines(); "
        "print(json.dumps({s: (lines(s)[-800:] "
        "if Path(f'/var/log/rca/{s}.jsonl').exists() else []) for s in svcs}))"
    )
    res = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            "docker-compose.core.yml",
            "exec",
            "-T",
            "gateway",
            "python",
            "-c",
            py_script,
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if res.returncode != 0 or not res.stdout.strip():
        return {svc: [] for svc in SERVICES}

    raw_by_svc = json.loads(res.stdout)
    result: dict[str, list[dict[str, Any]]] = {}
    for svc in SERVICES:
        in_window: list[dict[str, Any]] = []
        for raw in raw_by_svc.get(svc) or []:
            raw = raw.strip()
            if not raw:
                continue
            try:
                entry = json.loads(raw)
                ts_str = entry.get("ts")
                if not ts_str:
                    continue
                ts = datetime.fromisoformat(ts_str)
                if window_start <= ts <= window_end:
                    in_window.append(entry)
            except Exception:  # noqa: BLE001
                continue

        if len(in_window) <= max_lines:
            result[svc] = in_window
            continue

        lifecycle = [
            e
            for e in in_window
            if e.get("msg") in ("config reloaded", "bounded memory leak active")
        ]
        errors = [
            e
            for e in in_window
            if e not in lifecycle and e.get("level") in ("ERROR", "WARNING")
        ]
        info = [e for e in in_window if e not in lifecycle and e not in errors]
        err_cap = max(0, max_lines - len(lifecycle) - 15)
        kept = lifecycle + errors[-err_cap:]
        info_cap = max(0, max_lines - len(kept))
        if info_cap > 0:
            kept.extend(info[-info_cap:])
        kept.sort(key=lambda e: e.get("ts", ""))
        result[svc] = kept[-max_lines:]
    return result


def _query_gateway_baseline(client: httpx.Client) -> tuple[float, float]:
    """Return (gateway_error_rate, gateway_p95_seconds) from Prometheus."""
    err_res = _prom_query(
        client,
        'sum(rate(http_request_errors_total{service="gateway"}[1m])) '
        '/ clamp_min(sum(rate(http_requests_total{service="gateway"}[1m])), 0.001)',
    )
    p95_res = _prom_query(
        client,
        "histogram_quantile(0.95, "
        'sum by (le) (rate(http_request_duration_seconds_bucket{service="gateway"}[1m])))',
    )
    gw_err = 0.0
    if err_res:
        val = float(err_res[0]["value"][1])
        gw_err = 0.0 if val != val else val  # NaN -> 0.0
    gw_p95 = 0.0
    if p95_res:
        val = float(p95_res[0]["value"][1])
        gw_p95 = 0.0 if val != val else val  # NaN -> 0.0
    return gw_err, gw_p95


def _wait_prometheus_baseline(
    client: httpx.Client,
    *,
    max_wait_s: float = 95.0,
    poll_s: float = 5.0,
    max_error_rate: float = 0.02,
    max_p95_s: float = 0.25,
) -> dict[str, Any]:
    """Poll Prometheus until gateway error rate and p95 return to baseline, or fail loudly."""
    start = time.monotonic()
    deadline = start + max_wait_s
    gw_err, gw_p95 = _query_gateway_baseline(client)
    while gw_err > max_error_rate or gw_p95 > max_p95_s:
        if time.monotonic() >= deadline:
            raise RuntimeError(
                f"Prometheus baseline not reached within {max_wait_s}s: "
                f"gateway error_rate={gw_err:.4f} (max {max_error_rate}), "
                f"p95={gw_p95:.3f}s (max {max_p95_s}s)"
            )
        time.sleep(poll_s)
        gw_err, gw_p95 = _query_gateway_baseline(client)
    return {
        "gateway_error_rate": round(gw_err, 6),
        "gateway_p95_s": round(gw_p95, 6),
        "waited_s": round(time.monotonic() - start, 2),
        "max_error_rate": max_error_rate,
        "max_p95_s": max_p95_s,
    }


def _wait_healthy(client: httpx.Client, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            r = client.post(
                f"{GATEWAY_URL}/checkout",
                json={"order_id": "healthcheck", "item_id": "sku-1"},
                timeout=3.0,
            )
            if r.status_code == 200:
                return
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1.0)


def record_scenario(
    scenario_id: str,
    *,
    duration_s: int = 6,
    concurrency: int = 5,
    wait_alert_s: int = 0,
    replay_dir: Path = DEFAULT_REPLAY_DIR,
) -> Path:
    """Inject scenario against live core stack, collect snapshot, revert, and save .json.gz."""
    scenario = load_scenario(scenario_id)
    has_changes = bool(scenario.get("injected_change"))
    abstain_expected = bool(scenario.get("abstain_expected", False))

    with httpx.Client() as client:
        _wait_healthy(client, timeout_s=15.0)
        pre_baseline = _wait_prometheus_baseline(client)
        window_start = datetime.now(UTC)

        run_rec = inject_scenario(scenario_id)
        if has_changes:
            time.sleep(2.4)  # Allow ConfigWatcher 2s poll to reload across containers

        load_stats = asyncio.run(run_load(GATEWAY_URL, duration_s, concurrency))
        if wait_alert_s > 0:
            time.sleep(wait_alert_s)

        window_end = datetime.now(UTC)
        metrics = _collect_metrics(client)
        metrics["loadgen_summary"] = load_stats
        alert = _collect_alert(client, scenario, window_start)
        commits = _collect_commits(
            DEFAULT_CONFIG_REPO,
            include_latest_diff=has_changes and not abstain_expected,
            baseline_only=abstain_expected,
        )

        if has_changes:
            revert_scenario(scenario_id)
            time.sleep(2.4)
        else:
            # Record clean run completion for unanswerable scenarios without modifying config_repo
            revert_scenario(scenario_id)

        _wait_healthy(client, timeout_s=20.0)
        post_baseline = _wait_prometheus_baseline(client)

    logs = _read_all_service_logs(window_start, window_end)

    affected = scenario.get("affected_service") or scenario["service"]
    snapshot = {
        "scenario_id": scenario_id,
        "recorded_at": datetime.now(UTC).isoformat(),
        "metadata": {
            "baseline_check": {
                "pre": pre_baseline,
                "post": post_baseline,
            }
        },
        "window": {"start": window_start.isoformat(), "end": window_end.isoformat()},
        "ground_truth": {
            "scenario_id": scenario_id,
            "fault_type": scenario["fault_type"],
            "affected_service": affected,
            "expected_root_cause": scenario["expected_root_cause"],
            "root_cause_category": scenario["root_cause_category"],
            "expected_runbook": scenario.get("expected_runbook")
            or scenario.get("expected_runbook_id"),
            "expected_commit": bool(scenario.get("expected_commit", False)),
            "abstain_expected": abstain_expected,
            "alert_name": scenario["alert_name"],
            "difficulty": scenario["difficulty"],
            "config_commit_sha": run_rec["config_commit_sha"] if has_changes else "none",
            "injected_change": scenario.get("injected_change") or {},
        },
        "alert": alert,
        "logs": logs,
        "metrics": metrics,
        "commits": commits,
    }

    replay_dir.mkdir(parents=True, exist_ok=True)
    out_path = replay_dir / f"{scenario_id}.json.gz"
    with gzip.open(out_path, "wt", encoding="utf-8") as fh:
        json.dump(snapshot, fh, separators=(",", ":"))
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Record live incident replay snapshots.")
    parser.add_argument("--scenario", default="s01", help="Scenario ID, e.g. s01")
    parser.add_argument("--all", action="store_true", help="Record all scenarios in scenarios/")
    parser.add_argument("--duration", type=int, default=6, help="Loadgen seconds per scenario")
    parser.add_argument("--concurrency", type=int, default=5, help="Concurrent loadgen workers")
    parser.add_argument(
        "--wait-alert",
        type=int,
        default=0,
        help="Extra seconds to wait for Alertmanager firing webhook",
    )
    parser.add_argument(
        "--missing",
        action="store_true",
        help="With --all, skip scenarios that already have evals/replay/<id>.json.gz",
    )
    args = parser.parse_args()

    targets = (
        sorted(p.stem for p in SCENARIOS_DIR.glob("s*.yaml"))
        if args.all
        else [args.scenario]
    )
    if args.missing:
        targets = [sid for sid in targets if not (DEFAULT_REPLAY_DIR / f"{sid}.json.gz").exists()]
    for sid in targets:
        out = record_scenario(
            sid,
            duration_s=args.duration,
            concurrency=args.concurrency,
            wait_alert_s=args.wait_alert,
        )
        size_kb = out.stat().st_size / 1024
        print(f"Recorded {sid} -> {out} ({size_kb:.1f} KiB)")


if __name__ == "__main__":
    main()
