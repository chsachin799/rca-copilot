"""Failure taxonomy auto-labeling for failed RCA evaluation runs."""

from __future__ import annotations

from collections import Counter
from typing import Any

FAILURE_LABELS = (
    "retrieval_miss",
    "wrong_hypothesis",
    "tool_error",
    "hallucinated_evidence",
    "context_overflow",
    "wrong_abstention",
)


def classify_failure(record: dict[str, Any]) -> str | None:
    """Assign a single primary failure taxonomy label, or None if the run passed."""
    if record.get("exact_accuracy", 0.0) >= 1.0 and record.get("faithfulness", 0.0) >= 1.0:
        return None

    errs = " ".join(str(e).lower() for e in (record.get("errors") or []))
    if "context" in errs or "token budget" in errs:
        return "context_overflow"
    if errs:
        return "tool_error"
    if record.get("hallucinated_refs"):
        return "hallucinated_evidence"

    pred_abstained = bool((record.get("predicted") or {}).get("abstained"))
    if bool(record.get("abstain_expected")) != pred_abstained:
        return "wrong_abstention"

    if not record.get("abstain_expected") and record.get("recall_at_5", 0.0) < 1.0:
        return "retrieval_miss"

    return "wrong_hypothesis"


def summarize_failure_taxonomy(records: list[dict[str, Any]]) -> dict[str, int]:
    """Count failures by taxonomy category across a list of scenario eval records."""
    counts: Counter[str] = Counter()
    for rec in records:
        label = classify_failure(rec)
        if label is not None:
            counts[label] += 1
    return {label: counts.get(label, 0) for label in FAILURE_LABELS}
