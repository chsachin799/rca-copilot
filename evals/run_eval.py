"""Resumable replay evaluation harness with test-split --final guard and failure taxonomy."""

from __future__ import annotations

import argparse
import json
import math
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agents.llm import LLMClient
from agents.llm_adapters import FailoverLLMRouter, MissingCredentialsError
from baselines.rule_based import AgentRunResult, run_rule_based
from baselines.single_agent import run_single_agent
from evals.failure_taxonomy import FAILURE_LABELS, summarize_failure_taxonomy
from evals.metrics import evaluate_run
from evals.replay_loader import load_replay_snapshot, load_split
from rag.retriever import DEFAULT_KNOWLEDGE_DIR, HybridRetriever

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "evals" / "results"
RUNS_DIR = RESULTS_DIR / "runs"
AUDIT_LOG = RESULTS_DIR / "test_split_audit.jsonl"

LLM_SYSTEMS = {"single_agent"}
EST_REQUESTS_PER_SCENARIO = {
    "rule_based": 0,
    "single_agent": 4,
}


def _mean_std(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    mean = sum(values) / len(values)
    var = sum((x - mean) ** 2 for x in values) / len(values)
    return round(mean, 4), round(math.sqrt(var), 4)


def run_system_on_scenario(
    system: str,
    scenario_id: str,
    *,
    retriever: HybridRetriever,
    llm_client: LLMClient | None = None,
) -> AgentRunResult:
    """Dispatch a system name to its runner."""
    if system == "rule_based":
        return run_rule_based(scenario_id, retriever=retriever)
    if system == "single_agent":
        if llm_client is None:
            raise MissingCredentialsError("single_agent requires an LLMClient with API keys.")
        return run_single_agent(scenario_id, llm_client=llm_client, retriever=retriever)
    raise ValueError(f"Unknown system '{system}'")


def evaluate_systems(
    systems: list[str],
    *,
    split: str = "dev",
    runs: int = 1,
    final: bool = False,
    overwrite: bool = False,
    llm_client: LLMClient | None = None,
    results_dir: Path = RESULTS_DIR,
    runs_dir: Path = RUNS_DIR,
    audit_log: Path = AUDIT_LOG,
    out_md_name: str = "baseline_dev.md",
    out_json_name: str = "baseline_dev.json",
    custom_runners: dict[str, Callable[[str, HybridRetriever], AgentRunResult]] | None = None,
) -> dict[str, Any]:
    """Run systems across `split` x `runs` in replay mode (resumable)."""
    if split == "test" and not final:
        raise PermissionError(
            "Refusing to evaluate on held-out 'test' split without explicit --final flag."
        )

    if split == "test" and final:
        audit_log.parent.mkdir(parents=True, exist_ok=True)
        audit_entry = {
            "timestamp": datetime.now(UTC).isoformat(),
            "systems": systems,
            "runs": runs,
            "split": split,
        }
        with audit_log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(audit_entry) + "\n")

    scenario_ids = load_split(split)
    retriever = HybridRetriever(DEFAULT_KNOWLEDGE_DIR, chunk_strategy="heading_aware")
    runs_dir.mkdir(parents=True, exist_ok=True)

    # Estimate pending LLM requests before starting
    needs_llm = any(s in LLM_SYSTEMS for s in systems)
    pending_llm_reqs = 0
    for sys_name in systems:
        per_req = EST_REQUESTS_PER_SCENARIO.get(sys_name, 0)
        if per_req == 0:
            continue
        for sid in scenario_ids:
            for r_idx in range(1, runs + 1):
                run_file = runs_dir / f"{sys_name}_{split}_{sid}_r{r_idx}.json"
                if overwrite or not run_file.exists():
                    pending_llm_reqs += per_req

    if needs_llm and pending_llm_reqs > 0:
        if llm_client is None:
            router = FailoverLLMRouter()
            if not router.has_credentials():
                raise MissingCredentialsError(
                    f"Estimated {pending_llm_reqs} LLM requests needed for {systems}, "
                    "but no GROQ_API_KEY / GEMINI_API_KEY found in .env or environment."
                )
            if pending_llm_reqs > router.remaining_daily_requests():
                raise RuntimeError(
                    f"Estimated {pending_llm_reqs} requests exceeds daily budget "
                    f"({router.remaining_daily_requests()})."
                )
            llm_client = router
        print(f"Estimated pending LLM requests: {pending_llm_reqs}")

    summaries: list[dict[str, Any]] = []
    taxonomy_rows: dict[str, dict[str, int]] = {}

    for sys_name in systems:
        all_records: list[dict[str, Any]] = []
        run_acc: list[float] = []
        run_faith: list[float] = []
        run_abs: list[float] = []

        for r_idx in range(1, runs + 1):
            run_records: list[dict[str, Any]] = []
            for sid in scenario_ids:
                run_file = runs_dir / f"{sys_name}_{split}_{sid}_r{r_idx}.json"
                if not overwrite and run_file.exists():
                    rec = json.loads(run_file.read_text(encoding="utf-8"))
                else:
                    snap = load_replay_snapshot(sid)
                    before_counts = (
                        dict(getattr(llm_client, "call_counts", {}))
                        if llm_client is not None
                        else {}
                    )
                    t0 = time.perf_counter()
                    if llm_client is not None and hasattr(llm_client, "run_id"):
                        llm_client.run_id = r_idx
                    if custom_runners and sys_name in custom_runners:
                        out = custom_runners[sys_name](sid, retriever)
                    else:
                        out = run_system_on_scenario(
                            sys_name,
                            sid,
                            retriever=retriever,
                            llm_client=llm_client,
                        )
                    elapsed = time.perf_counter() - t0
                    rec = evaluate_run(
                        out.report,
                        snap,
                        retrieved_docs=out.retrieved_docs,
                        retrieved_refs=out.retrieved_refs,
                        tool_calls=out.tool_calls,
                        latency_s=elapsed,
                        tokens=out.tokens,
                        requests=out.requests,
                        errors=out.errors,
                    )
                    rec["system"] = sys_name
                    rec["split"] = split
                    rec["run"] = r_idx
                    if llm_client is not None and hasattr(llm_client, "call_counts"):
                        after_counts = dict(llm_client.call_counts)
                        rec["provider_model_counts"] = {
                            k: after_counts[k] - before_counts.get(k, 0)
                            for k in after_counts
                            if after_counts[k] - before_counts.get(k, 0) > 0
                        }
                    else:
                        rec["provider_model_counts"] = {}
                    run_file.write_text(json.dumps(rec, indent=2), encoding="utf-8")
                run_records.append(rec)
                all_records.append(rec)

            run_acc.append(sum(r["exact_accuracy"] for r in run_records) / max(1, len(run_records)))
            run_faith.append(sum(r["faithfulness"] for r in run_records) / max(1, len(run_records)))
            abs_cases = [r for r in run_records if r["abstain_expected"]]
            run_abs.append(
                sum(r["abstention_correct"] for r in abs_cases) / max(1, len(abs_cases))
            )

        acc_mean, acc_std = _mean_std(run_acc)
        faith_mean, faith_std = _mean_std(run_faith)
        abs_mean, _ = _mean_std(run_abs)
        non_abs = [r for r in all_records if not r["abstain_expected"]]
        r3_mean = round(
            sum(r["recall_at_3"] for r in non_abs) / max(1, len(non_abs)), 4
        )
        traj_mean = round(
            sum(r["trajectory_recall"] for r in all_records) / max(1, len(all_records)), 4
        )
        lat_mean = round(
            sum(r["latency_s"] for r in all_records) / max(1, len(all_records)), 4
        )
        tok_total = sum(int(r["tokens"]) for r in all_records)
        req_total = sum(int(r["requests"]) for r in all_records)

        taxonomy_rows[sys_name] = summarize_failure_taxonomy(all_records)
        pm_totals: dict[str, int] = {}
        for r in all_records:
            for k, v in (r.get("provider_model_counts") or {}).items():
                pm_totals[k] = pm_totals.get(k, 0) + int(v)

        summaries.append(
            {
                "system": sys_name,
                "split": split,
                "runs": runs,
                "n_scenarios": len(scenario_ids),
                "accuracy_mean": acc_mean,
                "accuracy_std": acc_std,
                "faithfulness_mean": faith_mean,
                "faithfulness_std": faith_std,
                "abstention_acc": abs_mean,
                "recall_at_3": r3_mean,
                "trajectory_recall": traj_mean,
                "avg_latency_s": lat_mean,
                "total_tokens": tok_total,
                "total_requests": req_total,
                "provider_model_counts": pm_totals,
            }
        )

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "split": split,
        "runs": runs,
        "summaries": summaries,
        "failure_taxonomy": taxonomy_rows,
    }
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / out_json_name).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        f"# Evaluation Results ({split} split, runs={runs})",
        "",
        "| System | Accuracy (mean +/- std) | Faithfulness | Abstention | Recall@3 | "
        "Trajectory | Avg Latency (s) | Tokens | Requests |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in summaries:
        md.append(
            f"| {s['system']} | {s['accuracy_mean']:.2f} +/- {s['accuracy_std']:.2f} | "
            f"{s['faithfulness_mean']:.2f} | {s['abstention_acc']:.2f} | "
            f"{s['recall_at_3']:.2f} | {s['trajectory_recall']:.2f} | "
            f"{s['avg_latency_s']:.3f} | {s['total_tokens']} | {s['total_requests']} |"
        )
    md.extend(
        [
            "",
            "## Failure Taxonomy",
            "",
            "| System | " + " | ".join(FAILURE_LABELS) + " |",
            "|---|" + "|".join(["---:"] * len(FAILURE_LABELS)) + "|",
        ]
    )
    for sys_name, counts in taxonomy_rows.items():
        vals = " | ".join(str(counts.get(lbl, 0)) for lbl in FAILURE_LABELS)
        md.append(f"| {sys_name} | {vals} |")

    md.extend(
        [
            "",
            "## Provider / Model Counts",
            "",
            "| System | Provider:Model Counts |",
            "|---|---|",
        ]
    )
    for s in summaries:
        pm = s.get("provider_model_counts") or {}
        pm_str = (
            ", ".join(f"{k}={v}" for k, v in sorted(pm.items()))
            if pm
            else "none (0 LLM calls)"
        )
        md.append(f"| {s['system']} | {pm_str} |")

    (results_dir / out_md_name).write_text("\n".join(md) + "\n", encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Run replay-mode RCA evaluations.")
    parser.add_argument(
        "--systems",
        nargs="+",
        default=["rule_based", "single_agent"],
        help="Systems to evaluate",
    )
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--final", action="store_true", help="Required for held-out test split")
    parser.add_argument("--overwrite", action="store_true", help="Ignore cached per-run JSONs")
    parser.add_argument("--out-md", default="baseline_dev.md")
    parser.add_argument("--out-json", default="baseline_dev.json")
    args = parser.parse_args()

    payload = evaluate_systems(
        args.systems,
        split=args.split,
        runs=args.runs,
        final=args.final,
        overwrite=args.overwrite,
        out_md_name=args.out_md,
        out_json_name=args.out_json,
    )
    for s in payload["summaries"]:
        print(
            f"{s['system']:16s} acc={s['accuracy_mean']:.2f}+/-{s['accuracy_std']:.2f} "
            f"faith={s['faithfulness_mean']:.2f} abstain={s['abstention_acc']:.2f} "
            f"reqs={s['total_requests']}"
        )


if __name__ == "__main__":
    main()
