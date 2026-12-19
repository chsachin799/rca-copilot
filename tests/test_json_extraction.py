"""Unit tests for JSON fence and stray-text stripping in FailoverLLMRouter."""

from __future__ import annotations

from pydantic import BaseModel

from agents.llm_adapters import FailoverLLMRouter


class _LogsSummaryOutput(BaseModel):
    evidence: list[str]
    summary: str


class _ReactStep(BaseModel):
    action: str
    service: str


def test_extract_json_payload_s15_markdown_fence() -> None:
    bad_s15 = (
        '```json\n{\n  "evidence": ["logs:inventory"],\n  "summary": "timeout"\n}'
        "\n```\nExtra trailing note."
    )
    extracted = FailoverLLMRouter._extract_json_payload(bad_s15)
    parsed = _LogsSummaryOutput.model_validate_json(extracted)
    assert parsed.evidence == ["logs:inventory"]
    assert parsed.summary == "timeout"


def test_extract_json_payload_s08_stray_leading_tokens() -> None:
    bad_s08 = '岨위원{"action": "call_tool", "service": "checkout"}'
    extracted = FailoverLLMRouter._extract_json_payload(bad_s08)
    parsed = _ReactStep.model_validate_json(extracted)
    assert parsed.action == "call_tool"
    assert parsed.service == "checkout"
