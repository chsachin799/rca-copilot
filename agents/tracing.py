"""Agent execution tracing: local JSONL primary + optional Langfuse Cloud Hobby (showcase only)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRACE_FILE = REPO_ROOT / "data" / "traces" / "agent_traces.jsonl"


def record_agent_trace(
    *,
    run_id: str,
    scenario_id: str,
    system: str,
    latency_s: float,
    tokens: int,
    requests: int,
    abstained: bool,
    category: str,
    affected_service: str,
    trace_file: Path = DEFAULT_TRACE_FILE,
    send_to_langfuse: bool = False,
) -> dict[str, Any]:
    """Write trace entry to local JSONL (always) and optionally to Langfuse Cloud Hobby."""
    entry = {
        "ts": datetime.now(UTC).isoformat(),
        "run_id": run_id,
        "scenario_id": scenario_id,
        "system": system,
        "latency_s": round(latency_s, 4),
        "tokens": tokens,
        "requests": requests,
        "estimated_usd": 0.0,
        "abstained": abstained,
        "category": category,
        "affected_service": affected_service,
        "langfuse_sent": False,
    }

    if send_to_langfuse and os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"):
        try:
            from langfuse import Langfuse  # type: ignore[import-not-found]

            lf = Langfuse(
                public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
                secret_key=os.getenv("LANGFUSE_SECRET_KEY"),
                host=os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com"),
            )
            lf.trace(
                id=run_id,
                name=f"rca-{system}-{scenario_id}",
                metadata=entry,
            )
            lf.flush()
            entry["langfuse_sent"] = True
        except Exception:  # noqa: BLE001
            entry["langfuse_sent"] = False

    trace_file.parent.mkdir(parents=True, exist_ok=True)
    with trace_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    return entry
