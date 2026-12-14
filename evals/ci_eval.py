"""Tiny deterministic CI replay evaluation (zero LLM API keys / zero network)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

from agents.graph import MultiAgentConfig, run_multi_agent
from agents.llm import LLMRequest, LLMResponse
from evals.metrics import evaluate_run
from evals.replay_loader import load_replay_snapshot
from rag.retriever import DEFAULT_KNOWLEDGE_DIR, HybridRetriever

REPO_ROOT = Path(__file__).resolve().parents[1]
THRESHOLD_FILE = REPO_ROOT / "evals" / "ci_threshold.yaml"


class _DeterministicCILLM:
    """Offline deterministic mock LLM for CI regression checks (zero secrets)."""

    provider_name = "ci-deterministic"

    def __init__(self, scenario_id: str) -> None:
        self.sid = scenario_id

    def generate(self, request: LLMRequest) -> LLMResponse:
        prompt = request.messages[-1].content
        if "TriagePlan" in prompt:
            body = {
                "plan_steps": ["Check logs", "Check metrics", "Check commits"],
                "focus_service": "all",
                "search_query": self.sid,
            }
        elif "LogsSummaryOutput" in prompt:
            ref = (
                "logs:checkout"
                if self.sid == "s01"
                else ("logs:gateway" if self.sid == "s06" else "logs:payment")
            )
            body = {
                "evidence": [
                    {
                        "source_type": "logs",
                        "source_ref": ref,
                        "summary": "ci snapshot evidence",
                    }
                ],
                "suspected_service": "checkout" if self.sid == "s01" else "gateway",
                "symptom_summary": "observed",
            }
        elif "HypothesisListOutput" in prompt:
            cat = (
                "db_pool_exhaustion"
                if self.sid == "s01"
                else ("bad_deploy" if self.sid == "s06" else "unknown")
            )
            svc = (
                "checkout"
                if self.sid == "s01"
                else ("gateway" if self.sid == "s06" else "unknown")
            )
            ref = (
                "logs:checkout"
                if self.sid == "s01"
                else ("logs:gateway" if self.sid == "s06" else "logs:payment")
            )
            body = {
                "hypotheses": [
                    {
                        "id": "h1",
                        "description": "CI check hypothesis",
                        "category": cat,
                        "affected_service": svc,
                        "confidence": 0.9,
                        "supporting_evidence_refs": [ref],
                    }
                ]
            }
        else:
            if self.sid == "s37":
                body = {
                    "decision": "abstain",
                    "root_cause": "root cause undetermined",
                    "category": "unknown",
                    "affected_service": "unknown",
                    "suggested_fix": "Abstain",
                    "confidence": 0.2,
                    "cited_refs": [],
                }
            else:
                cat = "db_pool_exhaustion" if self.sid == "s01" else "bad_deploy"
                svc = "checkout" if self.sid == "s01" else "gateway"
                ref = "logs:checkout" if self.sid == "s01" else "logs:gateway"
                body = {
                    "decision": "accept",
                    "root_cause": f"CI verified {cat}",
                    "category": cat,
                    "affected_service": svc,
                    "suggested_fix": "Revert change",
                    "confidence": 0.9,
                    "cited_refs": [ref],
                }
        return LLMResponse(content=json.dumps(body), model=request.model, provider="ci")

    def generate_structured(self, request: LLMRequest, schema):
        return schema.model_validate_json(self.generate(request).content)


def run_ci_eval() -> int:
    cfg = yaml.safe_load(THRESHOLD_FILE.read_text(encoding="utf-8"))
    scenarios = list(cfg["scenarios"])
    min_acc = float(cfg["min_accuracy"])
    min_faith = float(cfg["min_faithfulness"])
    rag = HybridRetriever(DEFAULT_KNOWLEDGE_DIR, chunk_strategy="heading_aware")

    records = []
    for sid in scenarios:
        snap = load_replay_snapshot(sid)
        out = run_multi_agent(
            sid,
            llm_client=_DeterministicCILLM(sid),
            retriever=rag,
            config=MultiAgentConfig(use_verifier=True),
        )
        rec = evaluate_run(
            out.report,
            snap,
            retrieved_docs=out.retrieved_docs,
            retrieved_refs=out.retrieved_refs,
            tool_calls=out.tool_calls,
            latency_s=0.01,
            tokens=out.tokens,
            requests=out.requests,
        )
        records.append(rec)

    acc = sum(r["exact_accuracy"] for r in records) / len(records)
    faith = sum(r["faithfulness"] for r in records) / len(records)
    print(f"CI replay eval (n={len(records)}): accuracy={acc:.2f} faithfulness={faith:.2f}")
    if acc < min_acc or faith < min_faith:
        print(f"FAIL: below threshold (min_accuracy={min_acc}, min_faithfulness={min_faith})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run_ci_eval())
