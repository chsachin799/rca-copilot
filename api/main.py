"""FastAPI webhook receiver for Alertmanager alerts (Phase 1A: stores alerts as JSON)."""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request

app = FastAPI(title="RCA Copilot API")


def _alerts_dir() -> Path:
    path = Path(os.getenv("RCA_ALERTS_DIR", "data/alerts"))
    path.mkdir(parents=True, exist_ok=True)
    return path


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/webhook/alert")
async def receive_alert(request: Request) -> dict[str, Any]:
    payload = await request.json()
    received_at = datetime.now(UTC).isoformat()
    alert_id = f"alert-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    record = {
        "alert_id": alert_id,
        "received_at": received_at,
        "payload": payload,
    }
    out_file = _alerts_dir() / f"{alert_id}.json"
    out_file.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return {"status": "received", "alert_id": alert_id, "file": str(out_file)}


@app.get("/alerts")
async def list_alerts() -> dict[str, Any]:
    alerts_dir = _alerts_dir()
    items = []
    for path in sorted(alerts_dir.glob("*.json"), reverse=True):
        items.append(json.loads(path.read_text(encoding="utf-8")))
    return {"count": len(items), "alerts": items}
