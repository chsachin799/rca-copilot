"""FastAPI app: Alertmanager webhook, RCA trigger endpoint, and human approval gate."""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from agents.actions import ApprovalStore
from agents.graph import run_multi_agent
from agents.llm_adapters import FailoverLLMRouter
from baselines.rule_based import run_rule_based

app = FastAPI(title="RCA Copilot API")


def _alerts_dir() -> Path:
    path = Path(os.getenv("RCA_ALERTS_DIR", "data/alerts"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _approval_store() -> ApprovalStore:
    base = Path(os.getenv("RCA_DATA_DIR", "data"))
    return ApprovalStore(
        runs_dir=base / "agent_runs",
        audit_log=base / "approval_audit.jsonl",
    )


class TriggerAlertRequest(BaseModel):
    """Request payload for POST /alert."""

    scenario_id: str = Field(default="s01")
    mode: str = Field(default="rule_based", description="rule_based | multi_agent")


class ApprovalDecisionRequest(BaseModel):
    """Body for POST /runs/{run_id}/approve or /reject."""

    reviewer: str = Field(default="human")
    note: str = Field(default="")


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


@app.post("/alert")
async def trigger_rca(req: TriggerAlertRequest) -> dict[str, Any]:
    """Run RCA investigation for a scenario and create a PENDING approval proposal."""
    if req.mode == "multi_agent":
        router = FailoverLLMRouter()
        out = run_multi_agent(req.scenario_id, llm_client=router)
    else:
        out = run_rule_based(req.scenario_id)

    run_id = f"run-{req.scenario_id}-{uuid.uuid4().hex[:8]}"
    store = _approval_store()
    record = store.create_proposal(run_id, out.report)
    return record.model_dump()


@app.get("/runs")
async def list_runs() -> dict[str, Any]:
    items = [r.model_dump() for r in _approval_store().list_runs()]
    return {"count": len(items), "runs": items}


@app.get("/runs/{run_id}")
async def get_run(run_id: str) -> dict[str, Any]:
    try:
        return _approval_store().get_run(run_id).model_dump()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/runs/{run_id}/approve")
async def approve_run(run_id: str, body: ApprovalDecisionRequest | None = None) -> dict[str, Any]:
    decision = body or ApprovalDecisionRequest()
    try:
        rec = _approval_store().decide(
            run_id,
            approve=True,
            reviewer=decision.reviewer,
            note=decision.note,
            execute_now=True,
        )
        return rec.model_dump()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/runs/{run_id}/reject")
async def reject_run(run_id: str, body: ApprovalDecisionRequest | None = None) -> dict[str, Any]:
    decision = body or ApprovalDecisionRequest()
    try:
        rec = _approval_store().decide(
            run_id,
            approve=False,
            reviewer=decision.reviewer,
            note=decision.note,
            execute_now=False,
        )
        return rec.model_dump()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
