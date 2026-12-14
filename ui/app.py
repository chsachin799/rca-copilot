"""Phase 6 Streamlit Replay UI for RCA Copilot (offline, replay-only, zero API keys)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import streamlit as st

from agents.actions import ApprovalStore
from agents.state import RCAReport
from baselines.rule_based import run_rule_based
from evals.replay_loader import list_scenarios, load_replay
from evals.run_eval import RUNS_DIR
from rag.retriever import HybridRetriever

st.set_page_config(page_title="RCA Copilot — Replay UI", layout="wide")


@st.cache_resource
def _get_retriever() -> HybridRetriever:
    return HybridRetriever.from_knowledge_dir()


def _load_cached_run(scenario_id: str) -> tuple[str, dict[str, Any] | None]:
    """Load the best available precomputed run for a scenario, if present on disk."""
    preferred_prefixes = [
        "multi_verifier_dev",
        "multi_verifier_test",
        "multi_no_verifier_dev",
        "single_agent_dev",
        "rule_based_dev",
    ]
    for prefix in preferred_prefixes:
        path = RUNS_DIR / f"{prefix}_{scenario_id}_r1.json"
        if path.exists():
            return prefix, json.loads(path.read_text(encoding="utf-8"))
    return "rule_based_live_replay", None


def main() -> None:
    st.title("RCA Copilot — Offline Replay & Approval UI")
    st.caption("Replay-only mode: zero API keys, zero live LLM calls.")

    scenarios = list_scenarios()
    if not scenarios:
        st.error("No replay snapshots found in evals/replay/.")
        return

    with st.sidebar:
        st.header("Incident Selection")
        selected_id = st.selectbox("Recorded Incident", scenarios, index=0)
        st.markdown("---")
        st.subheader("Human vs Agent Time")
        st.caption("Enter your own observed timings (left blank by default).")
        human_mins = st.text_input("Human triage time (min)", value="", placeholder="e.g. 25")
        agent_secs = st.text_input("Agent replay time (sec)", value="", placeholder="e.g. 4.2")
        if human_mins.strip() and agent_secs.strip():
            try:
                h_val = float(human_mins)
                a_val = float(agent_secs) / 60.0
                if a_val > 0:
                    st.metric("Speedup", f"{h_val / a_val:.1f}x")
            except ValueError:
                st.warning("Enter numeric values to compute speedup.")

    snapshot = load_replay(selected_id)
    source_label, cached = _load_cached_run(selected_id)

    if cached and isinstance(cached.get("report"), dict):
        report = RCAReport.model_validate(cached["report"])
        steps = cached.get("steps") or ["Loaded precomputed run from disk."]
    else:
        res = run_rule_based(selected_id, retriever=_get_retriever())
        report = res.report
        steps = [
            "1. Loaded compressed replay snapshot (logs, metrics, traces, commits, alerts).",
            "2. Executed offline rule-based + hybrid RAG triage (no LLM key required).",
            "3. Generated structured RCAReport with grounded evidence citations.",
        ]

    col_left, col_right = st.columns([1.1, 1.0])

    with col_left:
        st.subheader(f"Incident `{selected_id}` — Agent Steps & Evidence")
        st.caption(f"Source: `{source_label}`")
        for step in steps:
            st.markdown(f"- {step}")

        with st.expander(f"Evidence Items ({len(report.evidence)})", expanded=True):
            if not report.evidence:
                st.info("No evidence items recorded.")
            for idx, ev in enumerate(report.evidence, start=1):
                st.markdown(f"**{idx}. [{ev.source_type}]** `{ev.source_ref}`")
                st.write(ev.summary)

        with st.expander("Raw Replay Snapshot Summary", expanded=False):
            st.json(
                {
                    "scenario_id": selected_id,
                    "alerts": len(snapshot.get("alerts", [])),
                    "commits": len(snapshot.get("commits", [])),
                    "log_services": list((snapshot.get("logs") or {}).keys()),
                }
            )

    with col_right:
        st.subheader("Final RCA Report")
        st.markdown(f"**Category:** `{report.category.value}`")
        st.markdown(f"**Affected Service:** `{report.affected_service}`")
        st.markdown(
            f"**Confidence:** `{report.confidence:.2f}` | **Abstained:** `{report.abstained}`"
        )
        st.markdown(f"**Root Cause:** {report.root_cause}")
        st.markdown(f"**Suggested Fix:** {report.suggested_fix}")

        st.markdown("---")
        st.subheader("Human Approval Gate")
        store = ApprovalStore(Path("data/approvals_ui.json"))
        record = store.create_or_get(report)
        st.markdown(f"**Current Gate Status:** `{record.status.value}`")

        c1, c2 = st.columns(2)
        with c1:
            if st.button("Approve", type="primary", use_container_width=True):
                updated = store.decide(
                    record.approval_id,
                    approved=True,
                    reviewer="ui_operator",
                    note="Approved via Streamlit Replay UI",
                )
                st.success(f"Approved ({updated.status.value}).")
        with c2:
            if st.button("Reject", use_container_width=True):
                updated = store.decide(
                    record.approval_id,
                    approved=False,
                    reviewer="ui_operator",
                    note="Rejected via Streamlit Replay UI",
                )
                st.warning(f"Rejected ({updated.status.value}).")


if __name__ == "__main__":
    main()
