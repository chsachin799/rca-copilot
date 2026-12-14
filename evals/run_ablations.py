"""Phase 4 ablation & final test-split evaluation runner (resumable + cached)."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from agents.graph import MultiAgentConfig, run_multi_agent
from agents.llm_adapters import FailoverLLMRouter, MissingCredentialsError
from baselines.rule_based import AgentRunResult, run_rule_based
from baselines.single_agent import run_single_agent
from evals.replay_loader import load_split
from evals.run_eval import RESULTS_DIR, RUNS_DIR, evaluate_systems
from rag.retriever import HybridRetriever

DEV_VARIANTS = [
    "rule_based",
    "single_agent",
    "multi_no_verifier",
    "multi_verifier",
    "multi_no_rerank",
    "multi_no_context",
]

EST_REQ_PER_SCENARIO = {
    "rule_based": 0,
    "single_agent": 4,
    "multi_no_verifier": 3,
    "multi_verifier": 4,
    "multi_no_rerank": 4,
    "multi_no_context": 4,
}


def run_ablations(
    *,
    systems: list[str] | None = None,
    split: str = "dev",
    runs: int = 1,
    final: bool = False,
    overwrite: bool = False,
    out_md_name: str = "ablation_dev.md",
    out_json_name: str = "ablation_dev.json",
    results_dir: Path = RESULTS_DIR,
    runs_dir: Path = RUNS_DIR,
) -> dict[str, Any]:
    """Run selected baseline and multi-agent ablation variants with disk cache + resume."""
    selected = systems or DEV_VARIANTS
    scenario_ids = load_split(split)

    # Estimate pending LLM requests for systems not yet saved on disk
    pending = 0
    for sys_name in selected:
        per = EST_REQ_PER_SCENARIO.get(sys_name, 4)
        if per == 0:
            continue
        for sid in scenario_ids:
            for r_idx in range(1, runs + 1):
                rf = runs_dir / f"{sys_name}_{split}_{sid}_r{r_idx}.json"
                if overwrite or not rf.exists():
                    pending += per

    router = FailoverLLMRouter()
    if pending > 0:
        if not router.has_credentials():
            raise MissingCredentialsError(
                f"Estimated {pending} LLM requests needed for {selected}, "
                "but no API keys found in .env."
            )
        if pending > router.remaining_daily_requests():
            raise RuntimeError(
                f"Estimated {pending} requests exceeds remaining daily budget "
                f"({router.remaining_daily_requests()})."
            )
        print(f"Estimated pending LLM requests (before cache hits): {pending}")

    custom_runners = {
        "rule_based": lambda sid, rag: run_rule_based(sid, retriever=rag),
        "single_agent": lambda sid, rag: run_single_agent(sid, llm_client=router, retriever=rag),
        "multi_no_verifier": lambda sid, rag: run_multi_agent(
            sid,
            llm_client=router,
            retriever=rag,
            config=MultiAgentConfig(use_verifier=False, use_reranker=True, use_context_mgmt=True),
        ),
        "multi_verifier": lambda sid, rag: run_multi_agent(
            sid,
            llm_client=router,
            retriever=rag,
            config=MultiAgentConfig(use_verifier=True, use_reranker=True, use_context_mgmt=True),
        ),
        "multi_no_rerank": lambda sid, rag: run_multi_agent(
            sid,
            llm_client=router,
            retriever=rag,
            config=MultiAgentConfig(use_verifier=True, use_reranker=False, use_context_mgmt=True),
        ),
        "multi_no_context": lambda sid, rag: run_multi_agent(
            sid,
            llm_client=router,
            retriever=rag,
            config=MultiAgentConfig(use_verifier=True, use_reranker=True, use_context_mgmt=False),
        ),
    }

    def _dispatch(name: str) -> Any:
        def _runner(sid: str, rag: HybridRetriever) -> AgentRunResult:
            return custom_runners[name](sid, rag)

        return _runner

    active_runners = {name: _dispatch(name) for name in selected}
    return evaluate_systems(
        selected,
        split=split,
        runs=runs,
        final=final,
        overwrite=overwrite,
        llm_client=router if pending > 0 else None,
        results_dir=results_dir,
        runs_dir=runs_dir,
        out_md_name=out_md_name,
        out_json_name=out_json_name,
        custom_runners=active_runners,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase 4 multi-agent ablations / final test.")
    parser.add_argument("--systems", nargs="+", default=DEV_VARIANTS)
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--final", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--out-md", default="ablation_dev.md")
    parser.add_argument("--out-json", default="ablation_dev.json")
    args = parser.parse_args()

    payload = run_ablations(
        systems=args.systems,
        split=args.split,
        runs=args.runs,
        final=args.final,
        overwrite=args.overwrite,
        out_md_name=args.out_md,
        out_json_name=args.out_json,
    )
    for s in payload["summaries"]:
        print(
            f"{s['system']:18s} acc={s['accuracy_mean']:.2f}+/-{s['accuracy_std']:.2f} "
            f"faith={s['faithfulness_mean']:.2f} abstain={s['abstention_acc']:.2f} "
            f"reqs={s['total_requests']}"
        )


if __name__ == "__main__":
    main()
