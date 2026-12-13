"""Unit tests for Phase 3 LLM adapters, baselines, faithfulness, taxonomy, and eval harness."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from agents.llm import LLMMessage, LLMRequest, LLMResponse
from agents.llm_adapters import (
    DiskLLMCache,
    FailoverLLMRouter,
    MissingCredentialsError,
    OpenAICompatibleProvider,
)
from agents.state import EvidenceItem, RCAReport, RootCauseCategory
from baselines.rule_based import run_rule_based
from baselines.single_agent import run_single_agent
from evals.failure_taxonomy import classify_failure
from evals.metrics import check_faithfulness
from evals.replay_loader import load_replay_snapshot
from evals.run_eval import evaluate_systems
from rag.retriever import DEFAULT_KNOWLEDGE_DIR, HybridRetriever


class _FakeReactLLM:
    provider_name = "fake-react"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        if self.calls == 1:
            content = json.dumps(
                {
                    "action": "call_tool",
                    "tool": "query_logs",
                    "args": {"service": "checkout", "level": "ERROR"},
                }
            )
        else:
            content = json.dumps(
                {
                    "action": "final_report",
                    "report": {
                        "root_cause": "Checkout DB pool exhausted causing PoolTimeout.",
                        "category": "db_pool_exhaustion",
                        "affected_service": "checkout",
                        "evidence": [
                            {
                                "source_type": "logs",
                                "source_ref": "logs:checkout",
                                "summary": "db pool exhausted in checkout logs",
                            }
                        ],
                        "suggested_fix": "Increase checkout pool_size to 10.",
                        "confidence": 0.9,
                        "abstained": False,
                    },
                }
            )
        return LLMResponse(content=content, model=request.model, provider=self.provider_name)

    def generate_structured(self, request: LLMRequest, schema):
        return schema.model_validate_json(self.generate(request).content)


def test_llm_failover_and_disk_cache(tmp_path: Path) -> None:
    def fail_429(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate_limit"})

    def ok_200(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "gemini-2.5-flash-lite",
                "choices": [{"message": {"content": "ok-from-backup"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    p1 = OpenAICompatibleProvider(
        "groq",
        api_key="k1",
        base_url="https://fake.groq",
        transport=httpx.MockTransport(fail_429),
    )
    p2 = OpenAICompatibleProvider(
        "gemini",
        api_key="k2",
        base_url="https://fake.gemini",
        transport=httpx.MockTransport(ok_200),
    )
    cache = DiskLLMCache(tmp_path / "cache.jsonl")
    router = FailoverLLMRouter(
        providers=[(p1, {"small": "llama-3.1-8b"}), (p2, {"small": "gemini-2.5-flash-lite"})],
        cache=cache,
    )

    req = LLMRequest(model="small", messages=[LLMMessage(role="user", content="hello")])
    r1 = router.generate(req)
    assert r1.provider == "gemini"
    assert r1.cached is False
    assert router.request_count == 1

    # Second call hits disk cache with zero network requests
    r2 = router.generate(req)
    assert r2.cached is True
    assert r2.content == "ok-from-backup"
    assert router.cache_hits == 1
    assert router.request_count == 1


def test_missing_credentials_raises_explicitly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    router = FailoverLLMRouter(providers=[], cache=DiskLLMCache(tmp_path / "c.jsonl"))
    req = LLMRequest(model="small", messages=[LLMMessage(role="user", content="hi")])
    with pytest.raises(MissingCredentialsError):
        router.generate(req)


def test_faithfulness_and_failure_taxonomy() -> None:
    snap = load_replay_snapshot("s01")
    valid_report = RCAReport(
        incident_id="s01",
        root_cause="Pool exhaustion",
        category=RootCauseCategory.DB_POOL_EXHAUSTION,
        affected_service="checkout",
        evidence=[
            EvidenceItem(
                source_type="logs",
                source_ref="logs:checkout",
                summary="db pool exhausted",
            )
        ],
        suggested_fix="Increase pool_size",
        confidence=0.8,
        abstained=False,
    )
    assert check_faithfulness(valid_report, snap)["faithfulness"] == 1.0

    bad_report = valid_report.model_copy(
        update={
            "evidence": [
                EvidenceItem(
                    source_type="logs",
                    source_ref="fabricated-trace-999999",
                    summary="invented claim",
                )
            ]
        }
    )
    faith_bad = check_faithfulness(bad_report, snap)
    assert faith_bad["faithfulness"] == 0.0
    assert faith_bad["hallucinated_refs"] == ["fabricated-trace-999999"]

    assert (
        classify_failure({"exact_accuracy": 0.0, "faithfulness": 0.0, "hallucinated_refs": ["x"]})
        == "hallucinated_evidence"
    )
    assert (
        classify_failure(
            {
                "exact_accuracy": 0.0,
                "faithfulness": 1.0,
                "abstain_expected": True,
                "predicted": {"abstained": False},
            }
        )
        == "wrong_abstention"
    )
    assert (
        classify_failure(
            {
                "exact_accuracy": 0.0,
                "faithfulness": 1.0,
                "abstain_expected": False,
                "recall_at_5": 0.0,
                "predicted": {"abstained": False},
            }
        )
        == "retrieval_miss"
    )


def test_rule_based_and_single_agent_baselines() -> None:
    rag = HybridRetriever(DEFAULT_KNOWLEDGE_DIR, chunk_strategy="heading_aware")
    out_s01 = run_rule_based("s01", retriever=rag)
    assert out_s01.report.category == RootCauseCategory.DB_POOL_EXHAUSTION
    assert out_s01.report.affected_service == "checkout"
    assert out_s01.requests == 0

    out_s37 = run_rule_based("s37", retriever=rag)
    assert out_s37.report.abstained is True
    assert out_s37.report.category == RootCauseCategory.UNKNOWN

    fake_llm = _FakeReactLLM()
    out_b = run_single_agent("s01", llm_client=fake_llm, retriever=rag)
    assert out_b.report.category == RootCauseCategory.DB_POOL_EXHAUSTION
    assert "query_logs" in out_b.tool_calls
    assert out_b.requests == 2


def test_eval_harness_test_guard_and_resumable(tmp_path: Path) -> None:
    with pytest.raises(PermissionError, match="--final"):
        evaluate_systems(
            ["rule_based"],
            split="test",
            final=False,
            results_dir=tmp_path,
            runs_dir=tmp_path / "runs",
            audit_log=tmp_path / "audit.jsonl",
        )

    payload = evaluate_systems(
        ["rule_based"],
        split="dev",
        runs=1,
        results_dir=tmp_path,
        runs_dir=tmp_path / "runs",
        audit_log=tmp_path / "audit.jsonl",
        out_md_name="baseline_dev.md",
        out_json_name="baseline_dev.json",
    )
    assert payload["summaries"][0]["n_scenarios"] == 20
    assert (tmp_path / "baseline_dev.md").exists()
    # Second call resumes from existing run JSONs
    payload2 = evaluate_systems(
        ["rule_based"],
        split="dev",
        runs=1,
        results_dir=tmp_path,
        runs_dir=tmp_path / "runs",
        audit_log=tmp_path / "audit.jsonl",
        out_md_name="baseline_dev.md",
        out_json_name="baseline_dev.json",
    )
    assert payload2["summaries"][0]["accuracy_mean"] == payload["summaries"][0]["accuracy_mean"]
