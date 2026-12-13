"""Validated Pydantic input/output models and safety caps for observability-mcp."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

MAX_LIMIT = 50
MAX_RESULT_CHARS = 8000
DEFAULT_TIMEOUT_S = 5.0
ALLOWED_SERVICES = {"gateway", "checkout", "payment", "inventory", "all", ""}
ALLOWED_LEVELS = {"INFO", "WARNING", "ERROR", "CRITICAL", ""}


class QueryLogsInput(BaseModel):
    """Input schema for `query_logs` (read-only)."""

    service: str = Field(
        default="all",
        description="Service name: gateway, checkout, payment, inventory, or all.",
    )
    start: str | None = Field(default=None, description="Optional ISO-8601 start timestamp.")
    end: str | None = Field(default=None, description="Optional ISO-8601 end timestamp.")
    level: str = Field(default="", description="Optional log level: INFO, WARNING, ERROR.")
    query: str = Field(default="", max_length=200, description="Optional substring filter.")
    limit: int = Field(default=25, ge=1, le=MAX_LIMIT)
    scenario_id: str | None = Field(default=None, description="Scenario ID in replay mode.")

    @field_validator("service")
    @classmethod
    def _validate_service(cls, v: str) -> str:
        val = v.strip().lower()
        if val not in ALLOWED_SERVICES:
            raise ValueError(f"Unsupported service '{v}'. Allowed: {sorted(ALLOWED_SERVICES)}")
        return val or "all"

    @field_validator("level")
    @classmethod
    def _validate_level(cls, v: str) -> str:
        val = v.strip().upper()
        if val not in ALLOWED_LEVELS:
            raise ValueError(f"Unsupported level '{v}'. Allowed: {sorted(ALLOWED_LEVELS)}")
        return val


class GetMetricsInput(BaseModel):
    """Input schema for `get_metrics` (read-only)."""

    promql: str = Field(
        ...,
        min_length=1,
        max_length=300,
        description=(
            "PromQL expression or metric key (e.g. error_rate, request_rate, "
            "p95_latency, simulated_memory_leak_bytes, http_requests_total)."
        ),
    )
    service: str = Field(default="all", description="Optional service filter.")
    start: str | None = Field(default=None, description="Optional ISO-8601 start timestamp.")
    end: str | None = Field(default=None, description="Optional ISO-8601 end timestamp.")
    scenario_id: str | None = Field(default=None, description="Scenario ID in replay mode.")

    @field_validator("service")
    @classmethod
    def _validate_service(cls, v: str) -> str:
        val = v.strip().lower()
        if val not in ALLOWED_SERVICES:
            raise ValueError(f"Unsupported service '{v}'.")
        return val or "all"


class GetTracesInput(BaseModel):
    """Input schema for `get_traces` (read-only request-ID correlation)."""

    service: str = Field(default="all", description="Optional service filter.")
    trace_id: str | None = Field(default=None, max_length=64, description="Specific trace ID.")
    start: str | None = Field(default=None, description="Optional ISO-8601 start timestamp.")
    end: str | None = Field(default=None, description="Optional ISO-8601 end timestamp.")
    min_duration_ms: float = Field(default=0.0, ge=0.0, le=60000.0)
    limit: int = Field(default=20, ge=1, le=MAX_LIMIT)
    scenario_id: str | None = Field(default=None, description="Scenario ID in replay mode.")

    @field_validator("service")
    @classmethod
    def _validate_service(cls, v: str) -> str:
        val = v.strip().lower()
        if val not in ALLOWED_SERVICES:
            raise ValueError(f"Unsupported service '{v}'.")
        return val or "all"


class ListRecentChangesInput(BaseModel):
    """Input schema for `list_recent_changes` (read-only git/config history)."""

    limit: int = Field(default=5, ge=1, le=20)
    scenario_id: str | None = Field(default=None, description="Scenario ID in replay mode.")


class ListAlertsInput(BaseModel):
    """Input schema for `list_alerts` (read-only)."""

    limit: int = Field(default=10, ge=1, le=MAX_LIMIT)
    scenario_id: str | None = Field(default=None, description="Scenario ID in replay mode.")


class ToolResult(BaseModel):
    """Uniform size-capped read-only tool response."""

    tool: str
    mode: Literal["replay", "live"]
    read_only: bool = True
    count: int = 0
    truncated: bool = False
    items: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
