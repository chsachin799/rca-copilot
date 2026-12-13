"""Unit tests for custom read-only observability-mcp server (replay + live DuckDB + safety)."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from mcp_servers.observability_mcp import (
    READ_ONLY_TOOLS,
    get_metrics,
    get_traces,
    list_alerts,
    list_recent_changes,
    mcp,
    query_logs,
)
from mcp_servers.observability_mcp.backends import LiveObservabilityBackend, _cap_items
from mcp_servers.observability_mcp.models import (
    MAX_RESULT_CHARS,
    GetTracesInput,
    ListRecentChangesInput,
    QueryLogsInput,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST_PATH = REPO_ROOT / "config" / "tool_allowlist.yaml"


def test_replay_mode_all_five_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RCA_OBS_MODE", "replay")

    logs_res = query_logs(service="checkout", level="ERROR", limit=10, scenario_id="s01")
    assert logs_res["mode"] == "replay"
    assert logs_res["read_only"] is True
    assert logs_res["count"] > 0
    assert all(item["service"] == "checkout" for item in logs_res["items"])

    metrics_res = get_metrics(promql="error_rate", service="checkout", scenario_id="s01")
    assert metrics_res["read_only"] is True
    assert metrics_res["count"] >= 0

    traces_res = get_traces(service="checkout", min_duration_ms=0.0, limit=10, scenario_id="s01")
    assert traces_res["read_only"] is True
    assert traces_res["count"] > 0
    assert "trace_id" in traces_res["items"][0]

    changes_res = list_recent_changes(limit=5, scenario_id="s06")
    assert changes_res["read_only"] is True
    assert changes_res["count"] > 0
    assert any("diff" in item for item in changes_res["items"])

    alerts_res = list_alerts(limit=5, scenario_id="s01")
    assert alerts_res["read_only"] is True
    assert alerts_res["count"] == 1
    assert alerts_res["items"][0]["payload"]["commonLabels"]["alertname"] == "HighErrorRate"


def test_live_duckdb_logs_traces_and_git_changes(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    checkout_log = log_dir / "checkout.jsonl"
    rows = [
        {
            "ts": "2026-12-13T17:00:00+00:00",
            "service": "checkout",
            "level": "ERROR",
            "msg": "db pool exhausted",
            "trace_id": "trace-live-1",
            "config_version": "abc1234",
            "latency_ms": 355.0,
        },
        {
            "ts": "2026-12-13T17:00:01+00:00",
            "service": "checkout",
            "level": "INFO",
            "msg": "request completed",
            "trace_id": "trace-live-2",
            "config_version": "abc1234",
            "latency_ms": 20.0,
        },
    ]
    checkout_log.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")

    cfg_repo = tmp_path / "config_repo"
    cfg_repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=cfg_repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "bot"], cwd=cfg_repo, check=True)
    subprocess.run(["git", "config", "user.email", "bot@local"], cwd=cfg_repo, check=True)
    (cfg_repo / "services.yaml").write_text("services:\n  checkout:\n    pool_size: 1\n")
    subprocess.run(["git", "add", "services.yaml"], cwd=cfg_repo, check=True)
    subprocess.run(
        ["git", "commit", "-m", "chore: set pool_size 1"],
        cwd=cfg_repo,
        check=True,
        capture_output=True,
    )

    backend = LiveObservabilityBackend(log_dir=log_dir, config_repo=cfg_repo)
    log_res = backend.query_logs(QueryLogsInput(service="checkout", level="ERROR", limit=10))
    assert log_res.mode == "live"
    assert log_res.count == 1
    assert log_res.items[0]["trace_id"] == "trace-live-1"

    trace_res = backend.get_traces(GetTracesInput(service="checkout", min_duration_ms=100.0))
    assert trace_res.count == 1
    assert trace_res.items[0]["trace_id"] == "trace-live-1"
    assert trace_res.items[0]["has_error"] is True

    chg_res = backend.list_recent_changes(ListRecentChangesInput(limit=3))
    assert chg_res.count == 1
    assert "pool_size" in chg_res.items[0]["diff"]


def test_input_validation_and_size_cap() -> None:
    with pytest.raises(ValidationError):
        QueryLogsInput(service="unknown_svc")
    with pytest.raises(ValidationError):
        QueryLogsInput(level="TRACE")
    with pytest.raises(ValidationError):
        QueryLogsInput(limit=500)

    huge_items = [{"payload": "x" * 2000} for _ in range(10)]
    kept, truncated = _cap_items(huge_items, max_chars=MAX_RESULT_CHARS)
    assert truncated is True
    assert len(json.dumps(kept)) <= MAX_RESULT_CHARS


def test_mcp_server_is_strictly_read_only_and_matches_allowlist() -> None:
    allowlist = yaml.safe_load(ALLOWLIST_PATH.read_text(encoding="utf-8"))
    mcp_tools_policy = allowlist["mcp_servers"]["observability-mcp"]["tools"]
    assert allowlist["mcp_servers"]["observability-mcp"]["read_only"] is True

    registered = asyncio.run(mcp.list_tools())
    registered_names = {t.name for t in registered}
    assert registered_names == set(READ_ONLY_TOOLS)
    assert registered_names == set(mcp_tools_policy.keys())
    for name, meta in mcp_tools_policy.items():
        assert meta["read_only"] is True, f"Tool {name} must be read_only"

    forbidden = set(allowlist["forbidden_in_investigation"])
    assert registered_names.isdisjoint(forbidden)
    for role in ("triage", "logs_metrics", "knowledge", "change", "hypothesis", "verifier"):
        role_tools = set(allowlist["agent_allowlists"][role])
        assert role_tools.isdisjoint(forbidden)
