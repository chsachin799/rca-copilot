"""Human approval gate state machine and post-approval action adapters."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from agents.state import RCAReport

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUNS_STORE = REPO_ROOT / "data" / "agent_runs"
DEFAULT_AUDIT_LOG = REPO_ROOT / "data" / "approval_audit.jsonl"
DEFAULT_ACTIONS_DIR = REPO_ROOT / "data" / "actions"

ApprovalStatus = Literal["proposed", "approved", "rejected", "executed"]


class ActionProposal(BaseModel):
    """Proposed remediation action awaiting human approval."""

    action_type: Literal["slack_summary", "github_issue", "github_fix_pr_draft"]
    title: str
    body: str


class ApprovalRecord(BaseModel):
    """Persisted approval state for an RCA run."""

    run_id: str
    incident_id: str
    status: ApprovalStatus = "proposed"
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    decided_at: str | None = None
    executed_at: str | None = None
    reviewer: str | None = None
    decision_note: str = ""
    report: RCAReport
    proposals: list[ActionProposal] = Field(default_factory=list)
    execution_results: list[dict[str, Any]] = Field(default_factory=list)
    trace_steps: list[dict[str, Any]] = Field(default_factory=list)


class SlackNotifier(Protocol):
    """Interface for Slack notification adapters."""

    def post_summary(self, run_id: str, title: str, body: str) -> dict[str, Any]: ...


class MockSlackNotifier:
    """File-backed mock Slack notifier (writes summaries to data/actions/slack_messages.jsonl)."""

    def __init__(self, out_file: Path = DEFAULT_ACTIONS_DIR / "slack_messages.jsonl") -> None:
        self.out_file = out_file

    def post_summary(self, run_id: str, title: str, body: str) -> dict[str, Any]:
        self.out_file.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "channel": "#rca-incidents-mock",
            "run_id": run_id,
            "title": title,
            "body": body,
            "posted_at": datetime.now(UTC).isoformat(),
            "mode": "mock",
        }
        with self.out_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        return entry


class GitHubActionAdapter:
    """Dry-run GitHub issue / fix-PR draft writer (requires explicit live flag + token for API)."""

    def __init__(self, out_file: Path = DEFAULT_ACTIONS_DIR / "github_actions.jsonl") -> None:
        self.out_file = out_file

    def execute(self, run_id: str, proposal: ActionProposal) -> dict[str, Any]:
        live = os.getenv("RCA_ENABLE_LIVE_GITHUB", "").lower() == "true" and bool(
            os.getenv("GITHUB_TOKEN", "").strip()
        )
        mode = "live_ready_dry_run" if live else "dry_run"
        self.out_file.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "run_id": run_id,
            "action_type": proposal.action_type,
            "title": proposal.title,
            "body": proposal.body,
            "created_at": datetime.now(UTC).isoformat(),
            "mode": mode,
        }
        with self.out_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        return entry


class ApprovalStore:
    """State-machine store: proposed -> approved|rejected -> executed, with audit logging."""

    def __init__(
        self,
        runs_dir: Path = DEFAULT_RUNS_STORE,
        audit_log: Path = DEFAULT_AUDIT_LOG,
        slack: SlackNotifier | None = None,
        github: GitHubActionAdapter | None = None,
    ) -> None:
        self.runs_dir = runs_dir
        self.audit_log = audit_log
        self.slack = slack or MockSlackNotifier()
        self.github = github or GitHubActionAdapter()

    def _run_path(self, run_id: str) -> Path:
        return self.runs_dir / f"{run_id}.json"

    def _append_audit(self, run_id: str, event: str, details: dict[str, Any]) -> None:
        self.audit_log.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": datetime.now(UTC).isoformat(),
            "run_id": run_id,
            "event": event,
            **details,
        }
        with self.audit_log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def create_proposal(
        self,
        run_id: str,
        report: RCAReport,
        *,
        trace_steps: list[dict[str, Any]] | None = None,
    ) -> ApprovalRecord:
        proposals = [
            ActionProposal(
                action_type="slack_summary",
                title=(
                    f"[RCA] {report.incident_id}: {report.category.value} "
                    f"({report.affected_service})"
                ),
                body=f"Root cause: {report.root_cause}\nFix: {report.suggested_fix}",
            ),
            ActionProposal(
                action_type="github_issue",
                title=(
                    f"Incident {report.incident_id}: {report.category.value} "
                    f"on {report.affected_service}"
                ),
                body=f"{report.root_cause}\n\nSuggested fix: {report.suggested_fix}",
            ),
        ]
        if not report.abstained:
            proposals.append(
                ActionProposal(
                    action_type="github_fix_pr_draft",
                    title=f"fix({report.affected_service}): remediate {report.category.value}",
                    body=f"Draft remediation for {report.incident_id}: {report.suggested_fix}",
                )
            )
        rec = ApprovalRecord(
            run_id=run_id,
            incident_id=report.incident_id,
            status="proposed",
            report=report,
            proposals=proposals,
            trace_steps=list(trace_steps or []),
        )
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._run_path(run_id).write_text(rec.model_dump_json(indent=2), encoding="utf-8")
        self._append_audit(run_id, "proposed", {"incident_id": report.incident_id})
        return rec

    def get_run(self, run_id: str) -> ApprovalRecord:
        path = self._run_path(run_id)
        if not path.exists():
            raise FileNotFoundError(f"Run not found: {run_id}")
        return ApprovalRecord.model_validate_json(path.read_text(encoding="utf-8"))

    def list_runs(self) -> list[ApprovalRecord]:
        if not self.runs_dir.exists():
            return []
        items = [
            ApprovalRecord.model_validate_json(p.read_text(encoding="utf-8"))
            for p in sorted(self.runs_dir.glob("*.json"), reverse=True)
        ]
        items.sort(key=lambda r: r.created_at, reverse=True)
        return items

    def decide(
        self,
        run_id: str,
        *,
        approve: bool,
        reviewer: str = "human",
        note: str = "",
        execute_now: bool = True,
    ) -> ApprovalRecord:
        rec = self.get_run(run_id)
        if rec.status != "proposed":
            raise ValueError(f"Cannot decide run '{run_id}' from status '{rec.status}'.")

        rec.status = "approved" if approve else "rejected"
        rec.decided_at = datetime.now(UTC).isoformat()
        rec.reviewer = reviewer
        rec.decision_note = note
        self._run_path(run_id).write_text(rec.model_dump_json(indent=2), encoding="utf-8")
        self._append_audit(run_id, rec.status, {"reviewer": reviewer, "note": note})

        if approve and execute_now:
            return self.execute_approved(run_id)
        return rec

    def execute_approved(self, run_id: str) -> ApprovalRecord:
        rec = self.get_run(run_id)
        if rec.status != "approved":
            raise PermissionError(
                f"Write actions blocked: run '{run_id}' is '{rec.status}', must be 'approved'."
            )
        results: list[dict[str, Any]] = []
        for prop in rec.proposals:
            if prop.action_type == "slack_summary":
                results.append(self.slack.post_summary(run_id, prop.title, prop.body))
            else:
                results.append(self.github.execute(run_id, prop))
        rec.status = "executed"
        rec.executed_at = datetime.now(UTC).isoformat()
        rec.execution_results = results
        self._run_path(run_id).write_text(rec.model_dump_json(indent=2), encoding="utf-8")
        self._append_audit(run_id, "executed", {"count": len(results)})
        return rec
