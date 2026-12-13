"""Unit tests for Phase 1A (no Docker required): JSONL logs, config hash reload, injector, API."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from api.main import app as api_app
from demo_app.services.common import (
    LOG_MAX_BYTES,
    ConfigWatcher,
    ServiceFaultConfig,
    apply_fault_switches,
    log_event,
    setup_json_logger,
)
from fault_injection.injector import inject_scenario, revert_scenario
from scripts.init_config_repo import init_config_repo

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_FILE = REPO_ROOT / "demo_app" / "config_template" / "services.yaml"
SCENARIOS_DIR = REPO_ROOT / "fault_injection" / "scenarios"


def test_json_logger_format_and_rotation_cap(tmp_path: Path) -> None:
    logger = setup_json_logger("test_svc", log_dir=tmp_path)
    try:
        rotating = [h for h in logger.handlers if isinstance(h, RotatingFileHandler)]
        assert len(rotating) == 1
        assert rotating[0].maxBytes == LOG_MAX_BYTES == 20 * 1024 * 1024

        log_event(
            logger,
            logging.INFO,
            "order processed",
            trace_id="trace-abc123",
            config_version="1a2b3c4",
            order_id="ord-42",
        )
        for handler in logger.handlers:
            handler.flush()

        log_file = tmp_path / "test_svc.jsonl"
        lines = log_file.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 1
        record = json.loads(lines[0])
        assert record["service"] == "test_svc"
        assert record["level"] == "INFO"
        assert record["msg"] == "order processed"
        assert record["trace_id"] == "trace-abc123"
        assert record["config_version"] == "1a2b3c4"
        assert record["order_id"] == "ord-42"
        assert "ts" in record
    finally:
        for handler in list(logger.handlers):
            handler.close()
        logger.handlers.clear()


def test_config_watcher_reloads_on_content_hash_only(tmp_path: Path) -> None:
    config_repo = tmp_path / "config_repo"
    init_config_repo(config_repo=config_repo, template_file=TEMPLATE_FILE)
    services_yaml = config_repo / "services.yaml"

    logger = setup_json_logger("checkout_watch", log_dir=tmp_path / "logs")
    reloads: list[tuple[int, str]] = []
    try:
        watcher = ConfigWatcher(
            "checkout",
            services_yaml,
            logger,
            on_reload=lambda cfg, ver: reloads.append((cfg.pool_size, ver)),
        )

        # Initial load detects content and records git SHA
        assert watcher.load_once() is True
        assert watcher.current.pool_size == 10
        initial_sha = watcher.config_version
        assert initial_sha != "unknown"
        assert len(reloads) == 1

        # Rewriting identical content with updated mtime must NOT reload
        raw = services_yaml.read_text(encoding="utf-8")
        services_yaml.write_text(raw, encoding="utf-8")
        os.utime(services_yaml, None)
        assert watcher.load_once() is False
        assert len(reloads) == 1

        # Changing content and committing in config_repo triggers reload with new SHA
        data = yaml.safe_load(raw)
        data["services"]["checkout"]["pool_size"] = 2
        services_yaml.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        subprocess.run(["git", "add", "services.yaml"], cwd=config_repo, check=True)
        subprocess.run(
            ["git", "commit", "-m", "test: reduce pool_size"],
            cwd=config_repo,
            check=True,
            capture_output=True,
        )
        new_sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=config_repo,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

        assert watcher.load_once() is True
        assert watcher.current.pool_size == 2
        assert watcher.config_version == new_sha
        assert new_sha != initial_sha
        assert reloads[-1] == (2, new_sha)

        for handler in logger.handlers:
            handler.flush()
        log_lines = [
            json.loads(line)
            for line in (tmp_path / "logs" / "checkout_watch.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        reload_events = [entry for entry in log_lines if entry["msg"] == "config reloaded"]
        assert len(reload_events) == 2
        assert reload_events[-1]["config_version"] == new_sha
    finally:
        for handler in list(logger.handlers):
            handler.close()
        logger.handlers.clear()


def test_init_config_repo_idempotent_and_injector_inject_revert(tmp_path: Path) -> None:
    config_repo = tmp_path / "config_repo"
    runs_dir = tmp_path / "runs"

    # Idempotent initialization keeps the same HEAD SHA
    init_config_repo(config_repo=config_repo, template_file=TEMPLATE_FILE)
    sha1 = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=config_repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    init_config_repo(config_repo=config_repo, template_file=TEMPLATE_FILE)
    sha2 = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=config_repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert sha1 == sha2

    # Inject s01
    injected = inject_scenario(
        "s01",
        scenarios_dir=SCENARIOS_DIR,
        config_repo=config_repo,
        template_file=TEMPLATE_FILE,
        runs_dir=runs_dir,
    )
    assert injected["status"] == "injected"
    assert injected["affected_service"] == "checkout"
    assert injected["reverted_at"] is None
    assert injected["config_commit_sha"] != sha1

    cfg_after_inject = yaml.safe_load((config_repo / "services.yaml").read_text(encoding="utf-8"))
    assert cfg_after_inject["services"]["checkout"]["pool_size"] == 1

    run_file = runs_dir / "s01.json"
    assert run_file.exists()
    saved_inject = json.loads(run_file.read_text(encoding="utf-8"))
    assert saved_inject["config_commit_sha"] == injected["config_commit_sha"]
    assert saved_inject["expected_root_cause"]

    # Revert s01
    reverted = revert_scenario(
        "s01",
        scenarios_dir=SCENARIOS_DIR,
        config_repo=config_repo,
        template_file=TEMPLATE_FILE,
        runs_dir=runs_dir,
    )
    assert reverted["status"] == "reverted"
    assert reverted["reverted_at"] is not None
    assert reverted["config_commit_sha"] == injected["config_commit_sha"]
    assert reverted["revert_commit_sha"] != injected["config_commit_sha"]

    cfg_after_revert = yaml.safe_load((config_repo / "services.yaml").read_text(encoding="utf-8"))
    baseline_cfg = yaml.safe_load(TEMPLATE_FILE.read_text(encoding="utf-8"))
    assert cfg_after_revert == baseline_cfg


def test_apply_fault_switches_error_rate_and_latency() -> None:
    cfg_ok = ServiceFaultConfig(pool_size=5, added_latency_ms=0, error_rate=0.0)
    asyncio.run(apply_fault_switches(cfg_ok))

    cfg_err = ServiceFaultConfig(pool_size=5, added_latency_ms=0, error_rate=1.0)
    with pytest.raises(RuntimeError, match="Injected fault error"):
        asyncio.run(apply_fault_switches(cfg_err))


def test_alert_webhook_and_service_trace_propagation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    alerts_dir = tmp_path / "alerts"
    monkeypatch.setenv("RCA_ALERTS_DIR", str(alerts_dir))

    with TestClient(api_app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        alert_payload = {
            "status": "firing",
            "alerts": [
                {
                    "status": "firing",
                    "labels": {"alertname": "HighErrorRate", "service": "checkout"},
                }
            ],
        }
        resp = client.post("/webhook/alert", json=alert_payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "received"

        listed = client.get("/alerts").json()
        assert listed["count"] == 1
        assert listed["alerts"][0]["payload"] == alert_payload

    # Payment service health/metrics/trace propagation (no Docker needed)
    import importlib

    cfg_file = tmp_path / "services.yaml"
    shutil.copy2(TEMPLATE_FILE, cfg_file)
    monkeypatch.setenv("RCA_CONFIG_PATH", str(cfg_file))
    monkeypatch.setenv("RCA_LOG_DIR", str(tmp_path / "svc_logs"))
    import demo_app.services.payment.main as payment_mod

    payment_mod = importlib.reload(payment_mod)
    try:
        with TestClient(payment_mod.app) as p_client:
            health = p_client.get("/health")
            assert health.status_code == 200
            assert health.json()["service"] == "payment"

            charge = p_client.post(
                "/charge",
                json={"order_id": "ord-99"},
                headers={"X-Trace-Id": "trace-xyz"},
            )
            assert charge.status_code == 200
            assert charge.headers["X-Trace-Id"] == "trace-xyz"

            metrics = p_client.get("/metrics")
            assert metrics.status_code == 200
            assert "http_requests_total" in metrics.text
    finally:
        for handler in list(payment_mod.logger.handlers):
            handler.close()
        payment_mod.logger.handlers.clear()
