"""Read-only observability-mcp server (Python MCP SDK, stdio transport)."""

from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from mcp_servers.observability_mcp.backends import (
    LiveObservabilityBackend,
    ObservabilityBackend,
    ReplayObservabilityBackend,
)
from mcp_servers.observability_mcp.models import (
    GetMetricsInput,
    GetTracesInput,
    ListAlertsInput,
    ListRecentChangesInput,
    QueryLogsInput,
)

READ_ONLY_TOOLS = (
    "query_logs",
    "get_metrics",
    "get_traces",
    "list_recent_changes",
    "list_alerts",
)

mcp = FastMCP("observability-mcp")


def get_backend(mode: str | None = None, scenario_id: str | None = None) -> ObservabilityBackend:
    """Select replay (default) or live observability backend."""
    selected = (mode or os.getenv("RCA_OBS_MODE", "replay")).strip().lower()
    if selected == "live":
        return LiveObservabilityBackend()
    return ReplayObservabilityBackend(default_scenario_id=scenario_id)


@mcp.tool()
def query_logs(
    service: str = "all",
    start: str | None = None,
    end: str | None = None,
    level: str = "",
    query: str = "",
    limit: int = 25,
    scenario_id: str | None = None,
) -> dict[str, Any]:
    """Read-only search over structured JSONL service logs (DuckDB live or replay snapshot)."""
    params = QueryLogsInput(
        service=service,
        start=start,
        end=end,
        level=level,
        query=query,
        limit=limit,
        scenario_id=scenario_id,
    )
    return get_backend(scenario_id=scenario_id).query_logs(params).model_dump()


@mcp.tool()
def get_metrics(
    promql: str,
    service: str = "all",
    start: str | None = None,
    end: str | None = None,
    scenario_id: str | None = None,
) -> dict[str, Any]:
    """Read-only query against Prometheus metrics or recorded replay metric snapshots."""
    params = GetMetricsInput(
        promql=promql,
        service=service,
        start=start,
        end=end,
        scenario_id=scenario_id,
    )
    return get_backend(scenario_id=scenario_id).get_metrics(params).model_dump()


@mcp.tool()
def get_traces(
    service: str = "all",
    trace_id: str | None = None,
    start: str | None = None,
    end: str | None = None,
    min_duration_ms: float = 0.0,
    limit: int = 20,
    scenario_id: str | None = None,
) -> dict[str, Any]:
    """Read-only distributed trace correlation across services by X-Trace-Id."""
    params = GetTracesInput(
        service=service,
        trace_id=trace_id,
        start=start,
        end=end,
        min_duration_ms=min_duration_ms,
        limit=limit,
        scenario_id=scenario_id,
    )
    return get_backend(scenario_id=scenario_id).get_traces(params).model_dump()


@mcp.tool()
def list_recent_changes(
    limit: int = 5,
    scenario_id: str | None = None,
) -> dict[str, Any]:
    """Read-only listing of recent config repository commits and diffs."""
    params = ListRecentChangesInput(limit=limit, scenario_id=scenario_id)
    return get_backend(scenario_id=scenario_id).list_recent_changes(params).model_dump()


@mcp.tool()
def list_alerts(
    limit: int = 10,
    scenario_id: str | None = None,
) -> dict[str, Any]:
    """Read-only listing of firing or recorded Alertmanager alerts."""
    params = ListAlertsInput(limit=limit, scenario_id=scenario_id)
    return get_backend(scenario_id=scenario_id).list_alerts(params).model_dump()


if __name__ == "__main__":
    mcp.run(transport="stdio")
