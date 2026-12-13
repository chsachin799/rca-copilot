"""Unit tests for Phase 1B fault switches, 40-scenario splits, and offline replay loader."""

from __future__ import annotations

import asyncio
import importlib
import json
import shutil
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from agents.state import RootCauseCategory
from demo_app.services.common import (
    MAX_MEMORY_LEAK_MB,
    BoundedMemoryLeaker,
    FaultSwitchError,
    ServiceFaultConfig,
    apply_fault_switches,
)
from evals.replay_loader import (
    DEFAULT_REPLAY_DIR,
    list_replay_scenarios,
    load_replay_snapshot,
    load_split,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SCENARIOS_DIR = REPO_ROOT / "fault_injection" / "scenarios"
TEMPLATE_FILE = REPO_ROOT / "demo_app" / "config_template" / "services.yaml"


def test_bounded_memory_leaker_caps_and_releases() -> None:
    leaker = BoundedMemoryLeaker("test_mem", hard_cap_mb=2)
    assert MAX_MEMORY_LEAK_MB == 96
    allocated = leaker.set_target_mb(500)
    assert allocated == 2
    assert leaker.allocated_mb == 2
    released = leaker.set_target_mb(0)
    assert released == 0
    assert leaker.allocated_mb == 0


def test_phase1b_fault_switches() -> None:
    with pytest.raises(FaultSwitchError) as crash_exc:
        asyncio.run(apply_fault_switches(ServiceFaultConfig(crash=True)))
    assert crash_exc.value.status_code == 503
    assert crash_exc.value.error_type == "ServiceDownError"

    with pytest.raises(FaultSwitchError) as mem_exc:
        asyncio.run(apply_fault_switches(ServiceFaultConfig(memory_leak_mb=120)))
    assert mem_exc.value.status_code == 503
    assert mem_exc.value.error_type == "MemoryExhaustedError"

    with pytest.raises(FaultSwitchError) as bad_dep_exc:
        asyncio.run(
            apply_fault_switches(
                ServiceFaultConfig(bad_dependency_url="http://bad-svc:8000"),
                has_http_downstream=False,
            )
        )
    assert bad_dep_exc.value.status_code == 502
    assert bad_dep_exc.value.error_type == "BadDependencyError"


def test_crash_health_and_endpoint_return_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_file = tmp_path / "services.yaml"
    data = yaml.safe_load(TEMPLATE_FILE.read_text(encoding="utf-8"))
    data["services"]["payment"]["crash"] = True
    cfg_file.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    monkeypatch.setenv("RCA_CONFIG_PATH", str(cfg_file))
    monkeypatch.setenv("RCA_LOG_DIR", str(tmp_path / "logs"))

    import demo_app.services.payment.main as payment_mod

    payment_mod = importlib.reload(payment_mod)
    try:
        with TestClient(payment_mod.app) as client:
            health = client.get("/health")
            assert health.status_code == 503
            assert health.json()["status"] == "down"

            charge = client.post("/charge", json={"order_id": "ord-crash"})
            assert charge.status_code == 503
    finally:
        for handler in list(payment_mod.logger.handlers):
            handler.close()
        payment_mod.logger.handlers.clear()
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_40_scenarios_and_stratified_splits() -> None:
    scenario_files = sorted(SCENARIOS_DIR.glob("s*.yaml"))
    assert len(scenario_files) == 40

    valid_categories = {c.value for c in RootCauseCategory}
    fault_types = set()
    abstain_count = 0

    for path in scenario_files:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data["id"] == path.stem
        assert data["affected_service"]
        assert data["expected_root_cause"]
        assert data["expected_runbook"]
        assert "expected_commit" in data
        assert data["root_cause_category"] in valid_categories
        fault_types.add(data["fault_type"])
        if data.get("abstain_expected"):
            abstain_count += 1
            assert data["root_cause_category"] == RootCauseCategory.UNKNOWN.value

    assert len(fault_types) == 9  # 8 fault types + unanswerable
    assert abstain_count == 4

    dev = load_split("dev")
    test = load_split("test")
    assert len(dev) == 20
    assert len(test) == 20
    assert set(dev).isdisjoint(set(test))
    assert len(set(dev) | set(test)) == 40


def test_replay_loader_reads_compressed_snapshots() -> None:
    recorded = list_replay_scenarios(DEFAULT_REPLAY_DIR)
    assert len(recorded) == 40, f"Expected 40 replay snapshots, found {len(recorded)}"

    for sid in recorded:
        snap = load_replay_snapshot(sid, DEFAULT_REPLAY_DIR)
        assert snap.scenario_id == sid
        assert snap.ground_truth.scenario_id == sid
        assert "payload" in snap.alert
        assert set(snap.logs.keys()) == {"gateway", "checkout", "payment", "inventory"}
        assert "loadgen_summary" in snap.metrics
        # Verify snapshots are compact compressed files (< 25 KiB each)
        gz_path = DEFAULT_REPLAY_DIR / f"{sid}.json.gz"
        assert gz_path.stat().st_size < 25 * 1024
        # Ensure logs contain valid structured JSON entries when present
        for entries in snap.logs.values():
            for entry in entries[:3]:
                assert json.loads(json.dumps(entry))["service"]
