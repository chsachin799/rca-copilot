"""Unit tests for Phase 4 context management, LangGraph multi-agent, and fault tolerance."""

from __future__ import annotations

import json
import time

from agents.context import normalize_log_template, reduce_logs
from agents.graph import (
    MultiAgentConfig,
    ToolBindings,
    call_with_retry,
    run_multi_agent,
)
from agents.llm import LLMRequest, LLMResponse
from agents.state import RootCauseCategory
from mcp_servers.observability_mcp import (
    get_metrics,
    get_traces,
    list_alerts,
    list_recent_changes,
    query_logs,
)
from rag.retriever import DEFAULT_KNOWLEDGE_DIR, HybridRetriever


class _FakeMultiAgentLLM:
    """Deterministic fake LLM testing small/large routing and optional verifier loopback."""

    provider_name = "fake-multi"

    def __init__(self, *, force_loop_once: bool = False, force_abstain: bool = False) -> None:
        self.force_loop_once = force_loop_once
        self.force_abstain = force_abstain
        self.models_seen: list[str] = []
        self.verifier_calls = 0

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.models_seen.append(request.model)
        prompt = request.messages[-1].content
        if "TriagePlan" in prompt:
            payload = {
                "plan_steps": ["Check logs", "Check metrics", "Check commits"],
                "focus_service": "checkout",
                "search_query": "checkout db pool exhausted",
            }
        elif "LogsSummaryOutput" in prompt:
            payload = {
                "evidence": [
                    {
                        "source_type": "logs",
                        "source_ref": "logs:checkout",
                        "summary": "db pool exhausted in checkout",
                    }
                ],
                "suspected_service": "checkout",
                "symptom_summary": "PoolTimeout 503 errors",
            }
        elif "HypothesisListOutput" in prompt:
            payload = {
                "hypotheses": [
                    {
                        "id": "h1",
                        "description": "Checkout DB pool size reduced causing PoolTimeout.",
                        "category": "db_pool_exhaustion",
                        "affected_service": "checkout",
                        "confidence": 0.9,
                        "supporting_evidence_refs": ["logs:checkout"],
                    }
                ]
            }
        else:
            self.verifier_calls += 1
            if self.force_loop_once and self.verifier_calls == 1:
                payload = {
                    "decision": "loop_back",
                    "follow_up_request": "Verify trace correlation in checkout",
                }
            elif self.force_abstain:
                payload = {
                    "decision": "abstain",
                    "root_cause": "root cause undetermined",
                    "category": "unknown",
                    "affected_service": "unknown",
                    "suggested_fix": "Collect external ingress telemetry.",
                    "confidence": 0.2,
                    "cited_refs": [],
                }
            else:
                payload = {
                    "decision": "accept",
                    "root_cause": "Checkout DB pool exhausted after pool_size change.",
                    "category": "db_pool_exhaustion",
                    "affected_service": "checkout",
                    "suggested_fix": "Restore pool_size to 10.",
                    "confidence": 0.92,
                    "cited_refs": ["logs:checkout"],
                }
        return LLMResponse(content=json.dumps(payload), model=request.model, provider="fake")

    def generate_structured(self, request: LLMRequest, schema):
        return schema.model_validate_json(self.generate(request).content)


def test_context_reduction_clusters_and_respects_budget() -> None:
    assert normalize_log_template("order ord-123 failed after 355.2 ms") == (
        "order <ID> failed after <NUM> ms"
    )
    raw = [
        {
            "service": "checkout",
            "level": "ERROR",
            "msg": f"db pool exhausted after 0.35 sec for ord-1-{i}",
            "trace_id": f"trace{i:04d}",
            "config_version": "318be23",
            "latency_ms": 355.0,
        }
        for i in range(40)
    ] + [
        {
            "service": "payment",
            "level": "INFO",
            "msg": "payment charged",
            "trace_id": f"trace-p-{i}",
            "config_version": "318be23",
            "latency_ms": 4.0,
        }
        for i in range(40)
    ]
    reduced = reduce_logs(raw, token_budget=250, enabled=True)
    assert reduced["mode"] == "clustered"
    assert reduced["total_lines"] == 80
    assert reduced["approx_tokens"] <= 260
    assert len(reduced["items"]) <= 12
    assert reduced["items"][0]["count"] == 40
    assert reduced["items"][0]["level"] == "ERROR"

    raw_mode = reduce_logs(raw, token_budget=250, enabled=False)
    assert raw_mode["mode"] == "raw"
    assert raw_mode["approx_tokens"] > reduced["approx_tokens"]


def test_langgraph_multi_agent_routing_verifier_loop_and_abstain() -> None:
    rag = HybridRetriever(DEFAULT_KNOWLEDGE_DIR, chunk_strategy="heading_aware")
    llm = _FakeMultiAgentLLM(force_loop_once=True)
    out = run_multi_agent(
        "s01",
        llm_client=llm,
        retriever=rag,
        config=MultiAgentConfig(use_verifier=True, use_reranker=True, use_context_mgmt=True),
    )
    assert out.report.category == RootCauseCategory.DB_POOL_EXHAUSTION
    assert out.report.affected_service == "checkout"
    assert out.report.abstained is False
    assert llm.verifier_calls == 2
    assert "small" in llm.models_seen
    assert "large" in llm.models_seen

    llm_abs = _FakeMultiAgentLLM(force_abstain=True)
    out_abs = run_multi_agent("s37", llm_client=llm_abs, retriever=rag)
    assert out_abs.report.abstained is True
    assert out_abs.report.category == RootCauseCategory.UNKNOWN
    assert "undetermined" in out_abs.report.root_cause.lower()


def test_tool_retries_timeout_and_graceful_partial_evidence() -> None:
    attempts = {"n": 0}

    def flaky_tool() -> dict:
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise RuntimeError("transient glitch")
        return {"ok": True}

    assert call_with_retry(flaky_tool, timeout_s=1.0, retries=2) == {"ok": True}
    assert attempts["n"] == 2

    def slow_tool(**_kwargs) -> dict:
        time.sleep(0.3)
        return {"items": []}

    def failing_metrics(**_kwargs) -> dict:
        raise RuntimeError("prometheus unreachable")

    rag = HybridRetriever(DEFAULT_KNOWLEDGE_DIR, chunk_strategy="heading_aware")
    llm = _FakeMultiAgentLLM()
    broken_tools = ToolBindings(
        list_alerts=list_alerts,
        query_logs=query_logs,
        get_metrics=failing_metrics,
        get_traces=slow_tool,
        list_recent_changes=list_recent_changes,
    )
    out = run_multi_agent(
        "s01",
        llm_client=llm,
        retriever=rag,
        config=MultiAgentConfig(tool_timeout_s=0.08, tool_retries=0),
        tools=broken_tools,
    )
    # Graph completes with partial evidence and records tool failures without crashing
    assert out.report.category == RootCauseCategory.DB_POOL_EXHAUSTION
    assert any("get_metrics" in err for err in out.errors)
    assert any("get_traces" in err for err in out.errors)
    assert get_metrics is not None
    assert get_traces is not None


def test_pinned_429_daily_vs_per_minute(tmp_path, monkeypatch) -> None:
    import httpx
    import pytest

    from agents.llm import LLMMessage
    from agents.llm_adapters import (
        DailyQuotaExhaustedError,
        DiskLLMCache,
        FailoverLLMRouter,
        OpenAICompatibleProvider,
    )

    sleeps: list[float] = []
    monkeypatch.setattr(time, "sleep", lambda s: sleeps.append(s))

    # 1) Daily quota 429 -> stops immediately with clear message, no retry sleep
    daily_calls = {"n": 0}

    def daily_handler(_req: httpx.Request) -> httpx.Response:
        daily_calls["n"] += 1
        return httpx.Response(
            429,
            json={
                "error": {
                    "code": 429,
                    "message": "Quota exceeded for GenerateRequestsPerDayPerProjectPerModel",
                }
            },
        )

    daily_provider = OpenAICompatibleProvider(
        "gemini",
        api_key="test-key",
        base_url="https://example.invalid",
        transport=httpx.MockTransport(daily_handler),
    )
    daily_router = FailoverLLMRouter(
        providers=[(daily_provider, {"small": "gemini-test"})],
        cache=DiskLLMCache(tmp_path / "daily_cache.jsonl"),
        pinned_provider="gemini",
        disable_failover=True,
        max_retries=5,
        min_interval_s=0.0,
    )
    req = LLMRequest(model="small", messages=[LLMMessage(role="user", content="hi")])
    with pytest.raises(DailyQuotaExhaustedError, match="daily quota exhausted, resume tomorrow"):
        daily_router.generate(req)
    assert daily_calls["n"] == 1
    assert sleeps == []

    # 2) Per-minute 429 with retryDelay in body -> retries and honors delay
    rpm_calls = {"n": 0}

    def rpm_handler(_req: httpx.Request) -> httpx.Response:
        rpm_calls["n"] += 1
        if rpm_calls["n"] == 1:
            return httpx.Response(
                429,
                json={
                    "error": {
                        "code": 429,
                        "message": "Rate limit exceeded per minute",
                        "details": [{"retryDelay": "12s"}],
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "model": "gemini-test",
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    rpm_provider = OpenAICompatibleProvider(
        "gemini",
        api_key="test-key",
        base_url="https://example.invalid",
        transport=httpx.MockTransport(rpm_handler),
    )
    rpm_router = FailoverLLMRouter(
        providers=[(rpm_provider, {"small": "gemini-test"})],
        cache=DiskLLMCache(tmp_path / "rpm_cache.jsonl"),
        pinned_provider="gemini",
        disable_failover=True,
        max_retries=5,
        min_interval_s=6.0,
    )
    resp = rpm_router.generate(req)
    assert resp.content == "ok"
    assert rpm_calls["n"] == 2
    assert any(s == 12.0 for s in sleeps)


def test_check_faithfulness_rejects_fabricated_claim() -> None:
    from agents.state import EvidenceItem, RCAReport
    from evals.metrics import check_faithfulness
    from evals.replay_loader import load_replay_snapshot

    snap = load_replay_snapshot("s01")
    bad_report = RCAReport(
        incident_id="s01",
        root_cause="Synthetic fabricated root cause",
        category=RootCauseCategory.DB_POOL_EXHAUSTION,
        affected_service="checkout",
        evidence=[
            EvidenceItem(
                source_type="logs",
                source_ref="logs:nonexistent_service:deadbeef99",
                summary="Fabricated log line",
            )
        ],
        suggested_fix="Do nothing",
        confidence=0.9,
        abstained=False,
    )
    res_bad = check_faithfulness(bad_report, snap)
    assert res_bad["faithfulness"] == 0.0
    assert res_bad["hallucinated_refs"] == ["logs:nonexistent_service:deadbeef99"]

    empty_report = bad_report.model_copy(update={"evidence": []})
    res_empty = check_faithfulness(empty_report, snap)
    assert res_empty["faithfulness"] == 0.0
    assert res_empty["hallucinated_refs"] == ["<no_evidence_cited>"]


def test_disk_cache_run_id_separates_repeated_runs(tmp_path) -> None:
    from agents.llm import LLMMessage
    from agents.llm_adapters import DiskLLMCache

    cache = DiskLLMCache(tmp_path / "run_cache.jsonl")
    req = LLMRequest(
        model="gemini-3.5-flash-lite",
        messages=[LLMMessage(role="user", content="diagnose")],
        temperature=0.0,
        max_tokens=128,
    )
    resp_r1 = LLMResponse(content="r1", model=req.model, provider="gemini")
    cache.put(req, resp_r1, run_id=1)

    hit_r1 = cache.get(req, run_id=1)
    assert hit_r1 is not None and hit_r1.content == "r1" and hit_r1.cached is True
    assert cache.get(req, run_id=2) is None
    assert cache.make_key(req, run_id=1) != cache.make_key(req, run_id=2)
    assert cache.make_key(req, run_id=2) != cache.make_key(req, run_id=3)
