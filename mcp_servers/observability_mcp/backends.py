"""Read-only replay and live backends for observability-mcp."""

from __future__ import annotations

import json
import os
import subprocess
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import duckdb
import httpx

from evals.replay_loader import DEFAULT_REPLAY_DIR, ReplaySnapshot, load_replay_snapshot
from mcp_servers.observability_mcp.models import (
    DEFAULT_TIMEOUT_S,
    MAX_RESULT_CHARS,
    GetMetricsInput,
    GetTracesInput,
    ListAlertsInput,
    ListRecentChangesInput,
    QueryLogsInput,
    ToolResult,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_REPO = REPO_ROOT / "demo_app" / "config_repo"


def _cap_items(
    items: list[dict[str, Any]],
    max_chars: int = MAX_RESULT_CHARS,
) -> tuple[list[dict[str, Any]], bool]:
    """Ensure serialized item list never exceeds max_chars."""
    kept: list[dict[str, Any]] = []
    total = 2
    for item in items:
        encoded = json.dumps(item, default=str)
        if kept and total + len(encoded) + 2 > max_chars:
            return kept, True
        kept.append(item)
        total += len(encoded) + 2
    return kept, False


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


class ObservabilityBackend(Protocol):
    """Read-only backend interface shared by replay and live modes."""

    mode: str

    def query_logs(self, params: QueryLogsInput) -> ToolResult: ...
    def get_metrics(self, params: GetMetricsInput) -> ToolResult: ...
    def get_traces(self, params: GetTracesInput) -> ToolResult: ...
    def list_recent_changes(self, params: ListRecentChangesInput) -> ToolResult: ...
    def list_alerts(self, params: ListAlertsInput) -> ToolResult: ...


class ReplayObservabilityBackend:
    """Offline backend backed by compressed evals/replay/<scenario>.json.gz snapshots."""

    mode = "replay"

    def __init__(
        self,
        replay_dir: Path = DEFAULT_REPLAY_DIR,
        default_scenario_id: str | None = None,
    ) -> None:
        self.replay_dir = replay_dir
        self.default_scenario_id = default_scenario_id or os.getenv("RCA_SCENARIO_ID", "s01")

    def _load(self, scenario_id: str | None) -> ReplaySnapshot:
        sid = scenario_id or self.default_scenario_id
        return load_replay_snapshot(sid, replay_dir=self.replay_dir)

    def query_logs(self, params: QueryLogsInput) -> ToolResult:
        snap = self._load(params.scenario_id)
        start_dt = _parse_iso(params.start)
        end_dt = _parse_iso(params.end)
        needle = params.query.strip().lower()

        svcs = (
            list(snap.logs.keys())
            if params.service == "all"
            else [params.service]
        )
        matched: list[dict[str, Any]] = []
        for svc in svcs:
            for entry in snap.logs.get(svc, []):
                if params.level and str(entry.get("level", "")).upper() != params.level:
                    continue
                ts_dt = _parse_iso(entry.get("ts"))
                if start_dt and ts_dt and ts_dt < start_dt:
                    continue
                if end_dt and ts_dt and ts_dt > end_dt:
                    continue
                if needle and needle not in json.dumps(entry, default=str).lower():
                    continue
                matched.append(entry)

        matched.sort(key=lambda e: str(e.get("ts", "")), reverse=True)
        limited = matched[: params.limit]
        capped, truncated = _cap_items(limited)
        return ToolResult(
            tool="query_logs",
            mode="replay",
            count=len(capped),
            truncated=truncated or len(matched) > len(capped),
            items=capped,
            metadata={"scenario_id": snap.scenario_id, "total_matched": len(matched)},
        )

    def get_metrics(self, params: GetMetricsInput) -> ToolResult:
        snap = self._load(params.scenario_id)
        expr = params.promql.strip().lower()

        # Map PromQL expressions or shorthand keys to recorded Prometheus metric groups
        alias_map = {
            "error_rate": "error_rate_by_service",
            "http_request_errors_total": "http_request_errors_total",
            "request_rate": "request_rate_by_service",
            "http_requests_total": "http_requests_total",
            "p95": "p95_latency_seconds_by_service",
            "latency": "p95_latency_seconds_by_service",
            "http_request_duration_seconds": "p95_latency_seconds_by_service",
            "memory": "simulated_memory_leak_bytes",
            "simulated_memory_leak_bytes": "simulated_memory_leak_bytes",
            "loadgen": "loadgen_summary",
        }
        selected_keys: list[str] = []
        if expr in snap.metrics:
            selected_keys = [expr]
        else:
            for needle, key in alias_map.items():
                if needle in expr and key in snap.metrics and key not in selected_keys:
                    selected_keys.append(key)
        if not selected_keys:
            selected_keys = [k for k in snap.metrics if k != "loadgen_summary"]

        items: list[dict[str, Any]] = []
        for key in selected_keys:
            val = snap.metrics.get(key)
            if isinstance(val, list):
                for series in val:
                    svc = (series.get("metric") or {}).get("service", "")
                    if params.service != "all" and svc and svc != params.service:
                        continue
                    items.append(
                        {
                            "metric_group": key,
                            "metric": series.get("metric", {}),
                            "value": series.get("value"),
                        }
                    )
            elif isinstance(val, dict):
                items.append({"metric_group": key, "summary": val})

        capped, truncated = _cap_items(items)
        return ToolResult(
            tool="get_metrics",
            mode="replay",
            count=len(capped),
            truncated=truncated,
            items=capped,
            metadata={"scenario_id": snap.scenario_id, "promql": params.promql},
        )

    def get_traces(self, params: GetTracesInput) -> ToolResult:
        snap = self._load(params.scenario_id)
        by_trace: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for entries in snap.logs.values():
            for entry in entries:
                tid = str(entry.get("trace_id", "-"))
                if tid == "-":
                    continue
                if params.trace_id and tid != params.trace_id:
                    continue
                by_trace[tid].append(entry)

        traces: list[dict[str, Any]] = []
        for tid, spans in by_trace.items():
            services = sorted({str(s.get("service", "")) for s in spans})
            if params.service != "all" and params.service not in services:
                continue
            latencies = [float(s["latency_ms"]) for s in spans if "latency_ms" in s]
            duration_ms = max(latencies) if latencies else 0.0
            if duration_ms < params.min_duration_ms:
                continue
            errors = [
                {"service": s.get("service"), "msg": s.get("msg"), "status": s.get("status_code")}
                for s in spans
                if s.get("level") == "ERROR" or int(s.get("status_code", 200)) >= 500
            ]
            traces.append(
                {
                    "trace_id": tid,
                    "services": services,
                    "duration_ms": round(duration_ms, 2),
                    "span_count": len(spans),
                    "has_error": bool(errors),
                    "errors": errors[:5],
                    "start_ts": min(str(s.get("ts", "")) for s in spans),
                }
            )

        traces.sort(key=lambda t: (t["has_error"], t["duration_ms"]), reverse=True)
        limited = traces[: params.limit]
        capped, truncated = _cap_items(limited)
        return ToolResult(
            tool="get_traces",
            mode="replay",
            count=len(capped),
            truncated=truncated or len(traces) > len(capped),
            items=capped,
            metadata={"scenario_id": snap.scenario_id, "total_traces": len(traces)},
        )

    def list_recent_changes(self, params: ListRecentChangesInput) -> ToolResult:
        snap = self._load(params.scenario_id)
        limited = snap.commits[: params.limit]
        capped, truncated = _cap_items(limited)
        return ToolResult(
            tool="list_recent_changes",
            mode="replay",
            count=len(capped),
            truncated=truncated or len(snap.commits) > len(capped),
            items=capped,
            metadata={"scenario_id": snap.scenario_id},
        )

    def list_alerts(self, params: ListAlertsInput) -> ToolResult:
        snap = self._load(params.scenario_id)
        alerts = [snap.alert] if snap.alert else []
        capped, truncated = _cap_items(alerts[: params.limit])
        return ToolResult(
            tool="list_alerts",
            mode="replay",
            count=len(capped),
            truncated=truncated,
            items=capped,
            metadata={"scenario_id": snap.scenario_id},
        )


class LiveObservabilityBackend:
    """Live backend using DuckDB over JSONL logs, Prometheus HTTP API, and read-only git log."""

    mode = "live"

    def __init__(
        self,
        *,
        log_dir: Path | None = None,
        prom_url: str | None = None,
        api_url: str | None = None,
        config_repo: Path = DEFAULT_CONFIG_REPO,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        self.log_dir = Path(log_dir or os.getenv("RCA_LOG_DIR", "logs"))
        self.prom_url = (prom_url or os.getenv("PROMETHEUS_URL", "http://localhost:9090")).rstrip(
            "/"
        )
        self.api_url = (api_url or os.getenv("RCA_API_URL", "http://localhost:8080")).rstrip("/")
        self.config_repo = config_repo
        self.timeout_s = timeout_s

    def _jsonl_glob(self, service: str) -> list[str]:
        if not self.log_dir.exists():
            return []
        if service == "all":
            return [str(p) for p in sorted(self.log_dir.glob("*.jsonl"))]
        target = self.log_dir / f"{service}.jsonl"
        return [str(target)] if target.exists() else []

    def query_logs(self, params: QueryLogsInput) -> ToolResult:
        files = self._jsonl_glob(params.service)
        if not files:
            return ToolResult(tool="query_logs", mode="live", count=0, items=[])

        con = duckdb.connect(":memory:")
        try:
            con.execute("SET statement_timeout = ?", [int(self.timeout_s * 1000)])
        except duckdb.Error:
            pass

        try:
            clauses = ["1=1"]
            bind: list[Any] = [files]
            if params.level:
                clauses.append("upper(CAST(level AS VARCHAR)) = ?")
                bind.append(params.level)
            if params.start:
                clauses.append("CAST(ts AS VARCHAR) >= ?")
                bind.append(params.start)
            if params.end:
                clauses.append("CAST(ts AS VARCHAR) <= ?")
                bind.append(params.end)
            if params.query:
                clauses.append("lower(CAST(msg AS VARCHAR)) LIKE ?")
                bind.append(f"%{params.query.lower()}%")

            where_sql = " AND ".join(clauses)
            sql = (
                f"SELECT * FROM read_json_auto(?, union_by_name=true, ignore_errors=true) "
                f"WHERE {where_sql} ORDER BY ts DESC LIMIT ?"
            )
            bind.append(params.limit)
            rel = con.execute(sql, bind)
            cols = [d[0] for d in rel.description]
            rows = [dict(zip(cols, row, strict=False)) for row in rel.fetchall()]
        finally:
            con.close()

        capped, truncated = _cap_items(rows)
        return ToolResult(
            tool="query_logs",
            mode="live",
            count=len(capped),
            truncated=truncated,
            items=capped,
        )

    def get_metrics(self, params: GetMetricsInput) -> ToolResult:
        with httpx.Client(timeout=self.timeout_s) as client:
            resp = client.get(f"{self.prom_url}/api/v1/query", params={"query": params.promql})
            resp.raise_for_status()
            payload = resp.json()
        raw_results = list((payload.get("data") or {}).get("result") or [])
        items: list[dict[str, Any]] = []
        for series in raw_results:
            svc = (series.get("metric") or {}).get("service", "")
            if params.service != "all" and svc and svc != params.service:
                continue
            items.append({"metric": series.get("metric", {}), "value": series.get("value")})
        capped, truncated = _cap_items(items)
        return ToolResult(
            tool="get_metrics",
            mode="live",
            count=len(capped),
            truncated=truncated,
            items=capped,
            metadata={"promql": params.promql},
        )

    def get_traces(self, params: GetTracesInput) -> ToolResult:
        files = self._jsonl_glob("all")
        if not files:
            return ToolResult(tool="get_traces", mode="live", count=0, items=[])

        con = duckdb.connect(":memory:")
        try:
            clauses = ["trace_id IS NOT NULL", "CAST(trace_id AS VARCHAR) != '-'"]
            bind: list[Any] = [files]
            if params.trace_id:
                clauses.append("CAST(trace_id AS VARCHAR) = ?")
                bind.append(params.trace_id)
            sql = (
                "SELECT CAST(trace_id AS VARCHAR) AS trace_id, "
                "list(DISTINCT CAST(service AS VARCHAR)) AS services, "
                "max(COALESCE(TRY_CAST(latency_ms AS DOUBLE), 0.0)) AS duration_ms, "
                "count(*) AS span_count, "
                "max(CASE WHEN upper(CAST(level AS VARCHAR))='ERROR' "
                "THEN 1 ELSE 0 END) AS has_err, "
                "min(CAST(ts AS VARCHAR)) AS start_ts "
                "FROM read_json_auto(?, union_by_name=true, ignore_errors=true) "
                f"WHERE {' AND '.join(clauses)} "
                "GROUP BY trace_id "
                "HAVING max(COALESCE(TRY_CAST(latency_ms AS DOUBLE), 0.0)) >= ? "
                "ORDER BY has_err DESC, duration_ms DESC LIMIT ?"
            )
            bind.extend([params.min_duration_ms, params.limit])
            rows = con.execute(sql, bind).fetchall()
        finally:
            con.close()

        traces: list[dict[str, Any]] = []
        for tid, services, dur, span_cnt, has_err, start_ts in rows:
            svc_list = sorted(str(s) for s in (services or []))
            if params.service != "all" and params.service not in svc_list:
                continue
            traces.append(
                {
                    "trace_id": tid,
                    "services": svc_list,
                    "duration_ms": round(float(dur or 0.0), 2),
                    "span_count": int(span_cnt),
                    "has_error": bool(has_err),
                    "start_ts": start_ts,
                }
            )
        capped, truncated = _cap_items(traces)
        return ToolResult(
            tool="get_traces",
            mode="live",
            count=len(capped),
            truncated=truncated,
            items=capped,
        )

    def list_recent_changes(self, params: ListRecentChangesInput) -> ToolResult:
        if not (self.config_repo / ".git").exists():
            return ToolResult(tool="list_recent_changes", mode="live", count=0, items=[])
        res = subprocess.run(
            ["git", "log", f"-n{params.limit}", "--pretty=format:%h%x1f%cI%x1f%s"],
            cwd=self.config_repo,
            timeout=self.timeout_s,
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
            if idx == 0:
                diff = subprocess.run(
                    ["git", "show", "--format=", "--unified=2", sha],
                    cwd=self.config_repo,
                    timeout=self.timeout_s,
                    check=False,
                    capture_output=True,
                    text=True,
                )
                entry["diff"] = diff.stdout.strip()[:2000]
            commits.append(entry)
        capped, truncated = _cap_items(commits)
        return ToolResult(
            tool="list_recent_changes",
            mode="live",
            count=len(capped),
            truncated=truncated,
            items=capped,
        )

    def list_alerts(self, params: ListAlertsInput) -> ToolResult:
        with httpx.Client(timeout=self.timeout_s) as client:
            resp = client.get(f"{self.api_url}/alerts")
            resp.raise_for_status()
            alerts = list(resp.json().get("alerts") or [])[: params.limit]
        capped, truncated = _cap_items(alerts)
        return ToolResult(
            tool="list_alerts",
            mode="live",
            count=len(capped),
            truncated=truncated,
            items=capped,
        )
