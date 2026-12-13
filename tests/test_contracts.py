"""Contract and smoke tests for Phase 0 scaffold and frozen interfaces."""

from pathlib import Path

import yaml
from pydantic import BaseModel

from agents.llm import (
    GeminiProvider,
    GroqProvider,
    LLMClient,
    LLMMessage,
    LLMRequest,
    LLMResponse,
)
from agents.state import (
    EvidenceItem,
    Hypothesis,
    IncidentState,
    RCAReport,
    RootCauseCategory,
)


class _DummyOutput(BaseModel):
    answer: str


class _FakeLLMProvider:
    provider_name = "fake"

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            content='{"answer": "ok"}',
            model=request.model,
            provider=self.provider_name,
        )

    def generate_structured(self, request: LLMRequest, schema: type[_DummyOutput]) -> _DummyOutput:
        resp = self.generate(request)
        return schema.model_validate_json(resp.content)


def test_state_schemas_contract() -> None:
    ev = EvidenceItem(
        source_type="logs",
        source_ref="checkout:trace-123",
        summary="Connection pool exhausted after 5s timeout",
    )
    assert ev.untrusted is True

    hyp = Hypothesis(
        id="h1",
        description="Postgres connection pool size too small for checkout load",
        category=RootCauseCategory.DB_POOL_EXHAUSTION,
        affected_service="checkout",
        confidence=0.85,
        supporting_evidence_refs=[ev.source_ref],
    )

    report = RCAReport(
        incident_id="inc-001",
        root_cause=hyp.description,
        category=hyp.category,
        affected_service="checkout",
        evidence=[ev],
        suggested_fix="Increase max_pool_size in config",
        confidence=0.85,
        abstained=False,
        checked_sources=["logs", "metrics"],
    )

    state = IncidentState(
        incident_id="inc-001",
        alert_name="CheckoutHighErrorRate",
        triage_plan=["check logs", "check db pool metrics"],
        evidence=[ev],
        hypotheses=[hyp],
        report=report,
    )
    assert state.loop_count == 0
    assert state.report is not None
    assert state.report.category == RootCauseCategory.DB_POOL_EXHAUSTION


def test_llm_interface_contract() -> None:
    fake: LLMClient = _FakeLLMProvider()
    assert isinstance(fake, LLMClient)

    req = LLMRequest(
        model="llama-3.1-8b-instant",
        messages=[LLMMessage(role="user", content="ping")],
    )
    out = fake.generate_structured(req, _DummyOutput)
    assert out.answer == "ok"

    groq = GroqProvider(api_key="test")
    gemini = GeminiProvider(api_key="test")
    assert isinstance(groq, LLMClient)
    assert isinstance(gemini, LLMClient)
    assert groq.provider_name == "groq"
    assert gemini.provider_name == "gemini"


def test_limits_yaml_loads() -> None:
    limits_path = Path(__file__).resolve().parents[1] / "config" / "limits.yaml"
    data = yaml.safe_load(limits_path.read_text(encoding="utf-8"))
    assert data["providers"]["groq"]["enabled"] is True
    assert data["providers"]["gemini"]["enabled"] is True
    assert data["providers"]["openrouter"]["enabled"] is False
