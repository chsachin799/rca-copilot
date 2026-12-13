"""Frozen provider-agnostic LLM interface for RCA Copilot.

Phase 0 defines the typed Protocol/base contract and stub adapters for Groq and Gemini only.
Additional free providers (OpenRouter, Cerebras, NVIDIA NIM) are listed in config/limits.yaml.
Do not change these interfaces without explicit approval (see .clinerules).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel, Field

T = TypeVar("T", bound=BaseModel)


class LLMMessage(BaseModel):
    """Single chat message."""

    role: str = Field(..., pattern="^(system|user|assistant)$")
    content: str


class LLMRequest(BaseModel):
    """Normalized request passed to any LLM provider."""

    model: str
    messages: list[LLMMessage]
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1024, gt=0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    """Normalized response returned by any LLM provider."""

    content: str
    model: str
    provider: str
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    cached: bool = Field(default=False)
    estimated_usd: float = Field(default=0.0, ge=0.0)


@runtime_checkable
class LLMClient(Protocol):
    """Provider-agnostic LLM client contract."""

    provider_name: str

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Execute a chat completion request."""
        ...

    def generate_structured(self, request: LLMRequest, schema: type[T]) -> T:
        """Execute a chat completion and validate output against a Pydantic schema."""
        ...


class BaseLLMProvider(ABC):
    """Base class for free-tier OpenAI-compatible providers."""

    provider_name: str = "base"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        self.api_key = api_key
        self.base_url = base_url

    @abstractmethod
    def generate(self, request: LLMRequest) -> LLMResponse:
        """Execute a chat completion request."""

    def generate_structured(self, request: LLMRequest, schema: type[T]) -> T:
        """Validate raw JSON response content against `schema`."""
        response = self.generate(request)
        return schema.model_validate_json(response.content)


class GroqProvider(BaseLLMProvider):
    """Stub adapter for Groq free tier (wired in Phase 3+)."""

    provider_name: str = "groq"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://api.groq.com/openai/v1",
    ) -> None:
        super().__init__(api_key=api_key, base_url=base_url)

    def generate(self, request: LLMRequest) -> LLMResponse:
        raise NotImplementedError("GroqProvider.generate will be implemented in Phase 3.")


class GeminiProvider(BaseLLMProvider):
    """Stub adapter for Google AI Studio (Gemini) free tier (wired in Phase 3+)."""

    provider_name: str = "gemini"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/",
    ) -> None:
        super().__init__(api_key=api_key, base_url=base_url)

    def generate(self, request: LLMRequest) -> LLMResponse:
        raise NotImplementedError("GeminiProvider.generate will be implemented in Phase 3.")
