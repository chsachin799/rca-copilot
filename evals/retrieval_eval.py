"""Retrieval evaluation over the 20 dev scenarios (chunking x retriever variants)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.replay_loader import ReplaySnapshot, load_replay_snapshot, load_split
from rag.chunker import ChunkStrategy
from rag.retriever import DEFAULT_KNOWLEDGE_DIR, HybridRetriever, RetrievalMode

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "evals" / "results"


def build_symptom_query(snap: ReplaySnapshot) -> str:
    """Construct a realistic symptom query from observable alert/logs/commits only (no leaks)."""
    alert_labels = snap.alert.get("payload", {}).get("commonLabels", {})
    alert_name = alert_labels.get("alertname", snap.ground_truth.alert_name)
    service = alert_labels.get("service", snap.ground_truth.affected_service)

    error_msgs: list[str] = []
    for svc_entries in snap.logs.values():
        for entry in svc_entries:
            if entry.get("level") in ("ERROR", "WARNING"):
                msg = str(entry.get("msg", ""))
                if msg and msg != "request completed" and msg not in error_msgs:
                    error_msgs.append(msg)
                    if len(error_msgs) >= 3:
                        break
        if len(error_msgs) >= 3:
            break

    commit_hint = ""
    if snap.commits:
        top_msg = str(snap.commits[0].get("message", ""))
        if top_msg and not top_msg.startswith("chore(config): initial"):
            commit_hint = top_msg

    # Include latency cue when HighLatencyP95 fired
    latency_cue = "high p95 latency slow" if alert_name == "HighLatencyP95" else ""
    parts = [alert_name, service, *error_msgs, commit_hint, latency_cue]
    return " ".join(p for p in parts if p).strip()


def evaluate_variant(
    retriever: HybridRetriever,
    snapshots: list[ReplaySnapshot],
    *,
    mode: RetrievalMode,
    use_reranker: bool,
) -> dict[str, Any]:
    """Compute recall@1, recall@3, recall@5, and MRR over unique doc_ids."""
    r1 = r3 = r5 = 0
    mrr_sum = 0.0
    per_scenario: list[dict[str, Any]] = []

    for snap in snapshots:
        query = build_symptom_query(snap)
        target_doc = snap.ground_truth.expected_runbook
        hits = retriever.search(
            query,
            top_k=15,
            mode=mode,
            use_reranker=use_reranker,
        )
        ranked_docs: list[str] = []
        for hit in hits:
            if hit.chunk.doc_id not in ranked_docs:
                ranked_docs.append(hit.chunk.doc_id)
            if len(ranked_docs) >= 5:
                break

        rank = ranked_docs.index(target_doc) + 1 if target_doc in ranked_docs else None
        if rank is not None:
            if rank <= 1:
                r1 += 1
            if rank <= 3:
                r3 += 1
            if rank <= 5:
                r5 += 1
            mrr_sum += 1.0 / rank

        per_scenario.append(
            {
                "scenario_id": snap.scenario_id,
                "target_doc": target_doc,
                "rank": rank,
                "top5": ranked_docs[:5],
            }
        )

    n = max(1, len(snapshots))
    return {
        "n": len(snapshots),
        "recall_at_1": round(r1 / n, 4),
        "recall_at_3": round(r3 / n, 4),
        "recall_at_5": round(r5 / n, 4),
        "mrr": round(mrr_sum / n, 4),
        "per_scenario": per_scenario,
    }


def run_retrieval_eval(
    *,
    knowledge_dir: Path = DEFAULT_KNOWLEDGE_DIR,
    results_dir: Path = RESULTS_DIR,
) -> dict[str, Any]:
    """Run all (chunk_strategy x mode/rerank) variants on the 20 dev scenarios and save results."""
    dev_ids = load_split("dev")
    snapshots = [load_replay_snapshot(sid) for sid in dev_ids]

    strategies: tuple[ChunkStrategy, ...] = ("fixed", "heading_aware")
    variants: tuple[tuple[str, RetrievalMode, bool], ...] = (
        ("bm25", "bm25", False),
        ("vector", "vector", False),
        ("hybrid", "hybrid", False),
        ("hybrid+rerank", "hybrid", True),
    )

    rows: list[dict[str, Any]] = []
    for chunking in strategies:
        retriever = HybridRetriever(knowledge_dir=knowledge_dir, chunk_strategy=chunking)
        for label, mode, use_rerank in variants:
            metrics = evaluate_variant(
                retriever,
                snapshots,
                mode=mode,
                use_reranker=use_rerank,
            )
            rows.append(
                {
                    "chunking": chunking,
                    "variant": label,
                    "num_chunks": len(retriever.chunks),
                    "embedder": retriever.embedder.name,
                    **metrics,
                }
            )

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "split": "dev",
        "num_scenarios": len(snapshots),
        "results": rows,
    }

    results_dir.mkdir(parents=True, exist_ok=True)
    json_path = results_dir / "retrieval_eval.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md_lines = [
        "# Phase 2 Retrieval Evaluation (dev split, n=20)",
        "",
        "| Chunking | Variant | Chunks | Recall@1 | Recall@3 | Recall@5 | MRR |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        md_lines.append(
            f"| {row['chunking']} | {row['variant']} | {row['num_chunks']} | "
            f"{row['recall_at_1']:.2f} | {row['recall_at_3']:.2f} | "
            f"{row['recall_at_5']:.2f} | {row['mrr']:.2f} |"
        )
    (results_dir / "retrieval_eval.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    summary = run_retrieval_eval()
    for r in summary["results"]:
        print(
            f"{r['chunking']:14s} {r['variant']:14s} "
            f"R@1={r['recall_at_1']:.2f} R@3={r['recall_at_3']:.2f} "
            f"R@5={r['recall_at_5']:.2f} MRR={r['mrr']:.2f}"
        )
