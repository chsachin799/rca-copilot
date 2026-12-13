"""Evaluation metrics: accuracy, recall@k, programmatic faithfulness, trajectory, abstention."""

from __future__ import annotations

import re
from typing import Any

from agents.llm import LLMClient, LLMMessage, LLMRequest
from agents.state import RCAReport, RootCauseCategory
from evals.replay_loader import ReplaySnapshot

TOKEN_RE = re.compile(r"[a-z0-9_]+")
JUDGE_PROMPT_TEMPLATE = (
    "You are an impartial SRE evaluator. Does the predicted root cause match the ground truth?\n"
    "Ground truth: {expected}\n"
    "Predicted: {predicted}\n"
    "Reply ONLY with JSON: {{\"match\": true|false, \"reason\": \"short\"}}."
)


def _tokens(text: str) -> set[str]:
    stop = {"the", "a", "an", "and", "or", "to", "of", "in", "on", "with", "for", "is", "was"}
    return {t for t in TOKEN_RE.findall(text.lower()) if t not in stop and len(t) > 1}


def collect_valid_source_refs(
    snapshot: ReplaySnapshot,
    retrieved_refs: list[str] | None = None,
) -> set[str]:
    """Build the set of real, verifiable source_refs present in this scenario's artifacts."""
    refs: set[str] = set()
    for svc, entries in snapshot.logs.items():
        refs.add(svc)
        for entry in entries:
            tid = str(entry.get("trace_id", "-"))
            if tid and tid != "-":
                refs.add(tid)
                refs.add(f"{svc}:{tid}")
                refs.add(f"logs:{svc}:{tid}")
            cv = str(entry.get("config_version", ""))
            if cv and cv != "unknown":
                refs.add(cv)
            refs.add(f"logs:{svc}")

    for commit in snapshot.commits:
        sha = str(commit.get("sha", ""))
        if sha:
            refs.add(sha)
            refs.add(f"commit:{sha}")

    if snapshot.alert:
        aid = str(snapshot.alert.get("alert_id", ""))
        if aid:
            refs.add(aid)
            refs.add(f"alert:{aid}")
        lbl = snapshot.alert.get("payload", {}).get("commonLabels", {})
        if lbl.get("alertname"):
            refs.add(f"alert:{lbl['alertname']}")

    for metric_key in snapshot.metrics:
        refs.add(metric_key)
        refs.add(f"metrics:{metric_key}")

    for r in retrieved_refs or []:
        refs.add(r)
        refs.add(f"runbook:{r}")
        refs.add(f"knowledge:{r}")
    return refs


def check_faithfulness(
    report: RCAReport,
    snapshot: ReplaySnapshot,
    *,
    retrieved_refs: list[str] | None = None,
) -> dict[str, Any]:
    """Programmatically verify that every EvidenceItem cites a real observable source_ref."""
    valid_refs = collect_valid_source_refs(snapshot, retrieved_refs=retrieved_refs)
    if report.abstained:
        # Abstained reports still should not cite fabricated refs
        bad = [
            ev.source_ref
            for ev in report.evidence
            if not _ref_matches(ev.source_ref, valid_refs)
        ]
        return {
            "faithfulness": 1.0 if not bad else 0.0,
            "valid_evidence_count": len(report.evidence) - len(bad),
            "total_evidence_count": len(report.evidence),
            "hallucinated_refs": bad,
        }

    if not report.evidence:
        return {
            "faithfulness": 0.0,
            "valid_evidence_count": 0,
            "total_evidence_count": 0,
            "hallucinated_refs": ["<no_evidence_cited>"],
        }

    bad = [ev.source_ref for ev in report.evidence if not _ref_matches(ev.source_ref, valid_refs)]
    valid_cnt = len(report.evidence) - len(bad)
    return {
        "faithfulness": round(valid_cnt / len(report.evidence), 4),
        "valid_evidence_count": valid_cnt,
        "total_evidence_count": len(report.evidence),
        "hallucinated_refs": bad,
    }


def _ref_matches(source_ref: str, valid_refs: set[str]) -> bool:
    ref = source_ref.strip()
    if not ref:
        return False
    if ref in valid_refs:
        return True
    # Allow structured prefixes like "checkout:trace-id" or "commit:abc1234" when token matches
    for part in re.split(r"[:/#\s]+", ref):
        if len(part) >= 5 and part in valid_refs:
            return True
    return False


def check_root_cause_text(
    expected: str,
    predicted: str,
    *,
    llm_judge: LLMClient | None = None,
    judge_model: str = "small",
) -> dict[str, Any]:
    """Deterministic token-overlap check first; optional LLM judge only when ambiguous."""
    exp_toks = _tokens(expected)
    pred_toks = _tokens(predicted)
    overlap = len(exp_toks & pred_toks) / max(1, len(exp_toks))
    if overlap >= 0.35:
        return {"text_match": True, "overlap": round(overlap, 4), "judge_used": False}
    if llm_judge is not None and overlap >= 0.15:
        from pydantic import BaseModel

        class _JudgeVerdict(BaseModel):
            match: bool
            reason: str

        req = LLMRequest(
            model=judge_model,
            messages=[
                LLMMessage(
                    role="user",
                    content=JUDGE_PROMPT_TEMPLATE.format(expected=expected, predicted=predicted),
                )
            ],
            temperature=0.0,
            max_tokens=128,
        )
        try:
            verdict = llm_judge.generate_structured(req, _JudgeVerdict)
            return {
                "text_match": bool(verdict.match),
                "overlap": round(overlap, 4),
                "judge_used": True,
                "judge_reason": verdict.reason,
            }
        except Exception:  # noqa: BLE001
            pass
    return {"text_match": False, "overlap": round(overlap, 4), "judge_used": False}


def compute_trajectory_score(
    tool_calls: list[str],
    *,
    abstain_expected: bool,
) -> dict[str, Any]:
    """Measure expected tool coverage and redundant repeated tool calls."""
    expected = (
        {"query_logs", "get_metrics", "list_recent_changes"}
        if abstain_expected
        else {"query_logs", "get_metrics", "list_recent_changes", "search_knowledge"}
    )
    called_set = set(tool_calls)
    recall = len(expected & called_set) / len(expected)
    redundant = max(0, len(tool_calls) - len(called_set))
    return {
        "trajectory_recall": round(recall, 4),
        "tools_called": tool_calls,
        "redundant_calls": redundant,
    }


def evaluate_run(
    report: RCAReport,
    snapshot: ReplaySnapshot,
    *,
    retrieved_docs: list[str],
    retrieved_refs: list[str],
    tool_calls: list[str],
    latency_s: float,
    tokens: int,
    requests: int,
    errors: list[str] | None = None,
    llm_judge: LLMClient | None = None,
) -> dict[str, Any]:
    """Compute full per-scenario evaluation record."""
    gt = snapshot.ground_truth
    faith = check_faithfulness(report, snapshot, retrieved_refs=retrieved_refs)
    traj = compute_trajectory_score(tool_calls, abstain_expected=gt.abstain_expected)
    text_eval = check_root_cause_text(
        gt.expected_root_cause,
        report.root_cause,
        llm_judge=llm_judge,
    )

    if gt.abstain_expected:
        abstain_correct = bool(
            report.abstained and report.category == RootCauseCategory.UNKNOWN
        )
        category_match = report.category == RootCauseCategory.UNKNOWN
        service_match = True
        exact_accuracy = abstain_correct
    else:
        abstain_correct = not report.abstained
        category_match = report.category.value == gt.root_cause_category
        service_match = report.affected_service == gt.affected_service
        exact_accuracy = bool(abstain_correct and category_match and service_match)

    target_rb = gt.expected_runbook
    recall_at_3 = float(target_rb in retrieved_docs[:3])
    recall_at_5 = float(target_rb in retrieved_docs[:5])

    return {
        "scenario_id": snapshot.scenario_id,
        "fault_type": gt.fault_type,
        "abstain_expected": gt.abstain_expected,
        "exact_accuracy": float(exact_accuracy),
        "category_match": float(category_match),
        "service_match": float(service_match),
        "abstention_correct": float(abstain_correct),
        "text_match": float(text_eval["text_match"]),
        "faithfulness": faith["faithfulness"],
        "hallucinated_refs": faith["hallucinated_refs"],
        "recall_at_3": recall_at_3,
        "recall_at_5": recall_at_5,
        "trajectory_recall": traj["trajectory_recall"],
        "redundant_calls": traj["redundant_calls"],
        "tokens": tokens,
        "requests": requests,
        "latency_s": round(latency_s, 4),
        "errors": list(errors or []),
        "predicted": {
            "category": report.category.value,
            "affected_service": report.affected_service,
            "abstained": report.abstained,
            "confidence": report.confidence,
            "root_cause": report.root_cause,
        },
        "expected": {
            "category": gt.root_cause_category,
            "affected_service": gt.affected_service,
            "expected_runbook": gt.expected_runbook,
        },
    }
