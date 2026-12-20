"""Free-tier LLM adapters, disk response cache, rate limiter, and provider failover.

Implements adapters behind the frozen `LLMClient` / `BaseLLMProvider` contract in `agents/llm.py`
without modifying `agents/llm.py`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import deque
from pathlib import Path
from typing import Any, TypeVar

import httpx
import yaml
from pydantic import BaseModel, ValidationError

from agents.llm import BaseLLMProvider, LLMMessage, LLMRequest, LLMResponse

T = TypeVar("T", bound=BaseModel)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIMITS_FILE = REPO_ROOT / "config" / "limits.yaml"
DEFAULT_CACHE_FILE = REPO_ROOT / ".cache" / "llm_cache.jsonl"


class MissingCredentialsError(RuntimeError):
    """Raised when no enabled LLM provider has a configured API key."""


class QuotaExhaustedError(RuntimeError):
    """Raised when all enabled LLM providers hit rate/daily limits or 429/5xx."""


class DailyQuotaExhaustedError(QuotaExhaustedError):
    """Raised when a provider reports an exhausted daily quota."""

    def __init__(self, message: str = "daily quota exhausted, resume tomorrow") -> None:
        super().__init__(message)


class RateLimitError(QuotaExhaustedError):
    """Raised when a provider returns HTTP 429 for a transient/per-minute limit."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


_DAILY_QUOTA_PATTERNS = (
    re.compile(r"\bper[_\s-]?day\b", re.IGNORECASE),
    re.compile(r"\bdaily\b", re.IGNORECASE),
    re.compile(r"PerDay", re.IGNORECASE),
    re.compile(r"requestsperday", re.IGNORECASE),
)

_RETRY_DELAY_PATTERNS = (
    re.compile(r'"retryDelay"\s*:\s*"([0-9]+(?:\.[0-9]+)?)s"', re.IGNORECASE),
    re.compile(r"retry\s+(?:in|after)\s+([0-9]+(?:\.[0-9]+)?)\s*s", re.IGNORECASE),
)


def is_daily_quota_error(body: str) -> bool:
    """Return True if a 429 error body indicates a daily quota exhaustion."""
    if not body:
        return False
    return any(pat.search(body) for pat in _DAILY_QUOTA_PATTERNS)


def parse_retry_after(
    headers: httpx.Headers | dict[str, str] | None = None,
    body: str = "",
) -> float | None:
    """Extract retry delay in seconds from Retry-After header or 429 body."""
    if headers:
        raw_header = None
        for key, val in headers.items():
            if key.lower() == "retry-after":
                raw_header = val
                break
        if raw_header is not None:
            try:
                delay = float(str(raw_header).strip())
                if delay >= 0:
                    return delay
            except ValueError:
                pass
    if body:
        for pat in _RETRY_DELAY_PATTERNS:
            m = pat.search(body)
            if m:
                try:
                    return float(m.group(1))
                except ValueError:
                    pass
    return None


def load_dotenv_into_env(env_path: Path = REPO_ROOT / ".env") -> None:
    """Load simple KEY=VALUE lines from .env if present without overriding existing env vars."""
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val


def strip_json_fences(text: str) -> str:
    """Extract JSON payload from optional markdown code fences."""
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        return fence.group(1).strip()
    return cleaned


class DiskLLMCache:
    """Append-only JSONL cache keyed by SHA-256 of (model, messages, temperature, max_tokens)."""

    def __init__(self, cache_file: Path = DEFAULT_CACHE_FILE) -> None:
        self.cache_file = cache_file
        self._entries: dict[str, LLMResponse] = {}
        self._load()

    def _load(self) -> None:
        if not self.cache_file.exists():
            return
        for line in self.cache_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                self._entries[rec["key"]] = LLMResponse.model_validate(rec["response"])
            except Exception:  # noqa: BLE001
                continue

    @staticmethod
    def make_key(request: LLMRequest, *, run_id: int | str | None = None) -> str:
        payload = {
            "model": request.model,
            "messages": [m.model_dump() for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "run_id": run_id,
        }
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def get(
        self,
        request: LLMRequest,
        *,
        run_id: int | str | None = None,
    ) -> LLMResponse | None:
        key = self.make_key(request, run_id=run_id)
        hit = self._entries.get(key)
        if hit is None:
            return None
        return hit.model_copy(update={"cached": True})

    def put(
        self,
        request: LLMRequest,
        response: LLMResponse,
        *,
        run_id: int | str | None = None,
    ) -> None:
        key = self.make_key(request, run_id=run_id)
        self._entries[key] = response
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        rec = {"key": key, "response": response.model_dump()}
        with self.cache_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")


class OpenAICompatibleProvider(BaseLLMProvider):
    """Live HTTP client for free OpenAI-compatible chat completion APIs (Groq, Gemini, etc.)."""

    def __init__(
        self,
        provider_name: str,
        *,
        api_key: str,
        base_url: str,
        rpm: int = 30,
        daily_requests: int = 1000,
        timeout_s: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(api_key=api_key, base_url=base_url.rstrip("/"))
        self.provider_name = provider_name
        self.rpm = max(1, rpm)
        self.daily_requests = max(1, daily_requests)
        self.timeout_s = timeout_s
        self._transport = transport
        self._recent_timestamps: deque[float] = deque()
        self._daily_count = 0

    def remaining_daily_budget(self) -> int:
        return max(0, self.daily_requests - self._daily_count)

    def _throttle_if_needed(self) -> None:
        now = time.monotonic()
        while self._recent_timestamps and now - self._recent_timestamps[0] >= 60.0:
            self._recent_timestamps.popleft()
        if len(self._recent_timestamps) >= self.rpm:
            sleep_for = max(0.05, 60.0 - (now - self._recent_timestamps[0]))
            time.sleep(min(sleep_for, 5.0))
        if self._daily_count >= self.daily_requests:
            raise QuotaExhaustedError(f"{self.provider_name} reached daily limit")

    def generate(self, request: LLMRequest) -> LLMResponse:
        self._throttle_if_needed()
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body: dict[str, Any] = {
            "model": request.model,
            "messages": [m.model_dump() for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }

        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                with httpx.Client(timeout=self.timeout_s, transport=self._transport) as client:
                    resp = client.post(url, headers=headers, json=body)
                if resp.status_code == 429:
                    body_text = resp.text or ""
                    if is_daily_quota_error(body_text):
                        raise DailyQuotaExhaustedError("daily quota exhausted, resume tomorrow")
                    retry_after = parse_retry_after(resp.headers, body_text)
                    raise RateLimitError(
                        f"{self.provider_name} HTTP 429 rate/quota limit",
                        retry_after=retry_after,
                    )
                if resp.status_code in (500, 502, 503, 504):
                    raise httpx.HTTPStatusError(
                        f"HTTP {resp.status_code}",
                        request=resp.request,
                        response=resp,
                    )
                resp.raise_for_status()
                data = resp.json()
                self._recent_timestamps.append(time.monotonic())
                self._daily_count += 1
                choice = (data.get("choices") or [{}])[0]
                content = (choice.get("message") or {}).get("content") or ""
                usage = data.get("usage") or {}
                return LLMResponse(
                    content=content,
                    model=str(data.get("model") or request.model),
                    provider=self.provider_name,
                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                    completion_tokens=int(usage.get("completion_tokens") or 0),
                    cached=False,
                    estimated_usd=0.0,
                )
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(0.5 * (2**attempt))

        raise QuotaExhaustedError(f"{self.provider_name} request failed: {last_exc}") from last_exc


class FailoverLLMRouter:
    """Routes LLM requests across free providers with disk caching and automatic failover."""

    provider_name = "failover_router"

    def __init__(
        self,
        providers: list[tuple[BaseLLMProvider, dict[str, str]]] | None = None,
        *,
        cache: DiskLLMCache | None = None,
        limits_file: Path = DEFAULT_LIMITS_FILE,
        pinned_provider: str | None = None,
        pinned_model: str | None = None,
        disable_failover: bool = False,
        max_retries: int = 10,
        min_interval_s: float = 6.0,
    ) -> None:
        self.limits = yaml.safe_load(limits_file.read_text(encoding="utf-8")) or {}
        self.cache = cache or DiskLLMCache()
        discovered = providers if providers is not None else self._discover_providers()
        if pinned_provider:
            discovered = [pm for pm in discovered if pm[0].provider_name == pinned_provider]
        self.providers: list[tuple[BaseLLMProvider, dict[str, str]]] = discovered
        self.pinned_provider = pinned_provider
        self.pinned_model = pinned_model
        self.disable_failover = disable_failover
        self.max_retries = max_retries
        self.min_interval_s = min_interval_s
        self.run_id: int | str | None = None
        self._last_call_ts: float | None = None
        self.request_count = 0
        self.cache_hits = 0
        self.call_counts: dict[str, int] = {}

    def _discover_providers(self) -> list[tuple[BaseLLMProvider, dict[str, str]]]:
        load_dotenv_into_env()
        configured: list[tuple[BaseLLMProvider, dict[str, str]]] = []
        for name, cfg in (self.limits.get("providers") or {}).items():
            if not cfg.get("enabled"):
                continue
            env_key = str(cfg.get("env_key") or "")
            api_key = os.getenv(env_key, "").strip()
            if not api_key:
                continue
            provider = OpenAICompatibleProvider(
                provider_name=name,
                api_key=api_key,
                base_url=str(cfg["base_url"]),
                rpm=int(cfg.get("rpm", 20)),
                daily_requests=int(cfg.get("daily_requests", 1000)),
            )
            models = {str(k): str(v) for k, v in (cfg.get("models") or {}).items()}
            configured.append((provider, models))
        return configured

    def has_credentials(self) -> bool:
        return len(self.providers) > 0

    def remaining_daily_requests(self) -> int:
        total = 0
        for prov, _ in self.providers:
            if isinstance(prov, OpenAICompatibleProvider):
                total += prov.remaining_daily_budget()
            else:
                total += 1000
        return total

    def _record_call(self, resp: LLMResponse) -> None:
        key = f"{resp.provider}:{resp.model}"
        self.call_counts[key] = self.call_counts.get(key, 0) + 1

    def resolve_model(self, requested_model: str, models_map: dict[str, str]) -> str:
        """Map logical tier ('small'|'large') or explicit model name to provider model."""
        if self.pinned_model:
            return self.pinned_model
        if requested_model in models_map:
            return models_map[requested_model]
        return requested_model

    def generate(self, request: LLMRequest) -> LLMResponse:
        if not self.providers:
            raise MissingCredentialsError(
                "No enabled LLM provider API keys found in environment or .env "
                "(expected GROQ_API_KEY and/or GEMINI_API_KEY)."
            )

        # Check cache using tier/model key first, then provider-specific resolved models
        cached = self.cache.get(request, run_id=self.run_id)
        if cached is not None:
            self.cache_hits += 1
            self._record_call(cached)
            return cached

        ordered_providers = self.providers
        if not self.disable_failover and request.model == "large" and len(self.providers) > 1:
            ordered_providers = sorted(
                self.providers,
                key=lambda pm: 0 if pm[0].provider_name == "groq" else 1,
            )

        errors: list[str] = []
        for provider, models_map in ordered_providers:
            resolved_model = self.resolve_model(request.model, models_map)
            prov_req = request.model_copy(update={"model": resolved_model})
            prov_cached = self.cache.get(prov_req, run_id=self.run_id)
            if prov_cached is not None:
                self.cache_hits += 1
                self._record_call(prov_cached)
                return prov_cached

            is_pinned = bool(self.disable_failover or self.pinned_provider)
            attempts = (self.max_retries + 1) if self.disable_failover else 1
            for attempt in range(attempts):
                if is_pinned and self.min_interval_s > 0 and self._last_call_ts is not None:
                    elapsed = time.monotonic() - self._last_call_ts
                    if elapsed < self.min_interval_s:
                        time.sleep(self.min_interval_s - elapsed)
                try:
                    self._last_call_ts = time.monotonic()
                    resp = provider.generate(prov_req)
                    self.request_count += 1
                    self._record_call(resp)
                    self.cache.put(request, resp, run_id=self.run_id)
                    self.cache.put(prov_req, resp, run_id=self.run_id)
                    return resp
                except DailyQuotaExhaustedError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    err_str = str(exc)
                    if is_daily_quota_error(err_str):
                        raise DailyQuotaExhaustedError(
                            "daily quota exhausted, resume tomorrow"
                        ) from exc
                    is_429 = (
                        isinstance(exc, RateLimitError)
                        or "429" in err_str
                        or "rate" in err_str.lower()
                    )
                    if self.disable_failover and is_429 and attempt < self.max_retries:
                        retry_after = getattr(exc, "retry_after", None)
                        if retry_after is None:
                            retry_after = parse_retry_after(None, err_str)
                        wait_s = (
                            max(0.0, float(retry_after))
                            if retry_after is not None
                            else min(60.0, 5.0 * (2**attempt))
                        )
                        time.sleep(wait_s)
                        continue
                    errors.append(f"{provider.provider_name}: {exc}")
                    break

        raise QuotaExhaustedError("All LLM providers failed or hit quota: " + " | ".join(errors))

    @staticmethod
    def _extract_json_payload(text: str) -> str:
        """Strip markdown code fences and stray leading/trailing text around JSON."""
        cleaned = strip_json_fences(text).strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        # Find first '{' or '[' and last '}' or ']'
        obj_start = cleaned.find("{")
        arr_start = cleaned.find("[")
        starts = [i for i in (obj_start, arr_start) if i != -1]
        if not starts:
            return cleaned
        start = min(starts)
        end_char = "}" if cleaned[start] == "{" else "]"
        end = cleaned.rfind(end_char)
        if end > start:
            return cleaned[start : end + 1]
        return cleaned

    def generate_structured(self, request: LLMRequest, schema: type[T]) -> T:
        """Generate and validate JSON output against `schema` with 1 repair retry."""
        resp = self.generate(request)
        raw = self._extract_json_payload(resp.content)
        try:
            return schema.model_validate_json(raw)
        except ValidationError as exc:
            repair_req = request.model_copy(
                update={
                    "messages": [
                        *request.messages,
                        LLMMessage(role="assistant", content=resp.content),
                        LLMMessage(
                            role="user",
                            content=(
                                f"Your previous JSON failed validation: {exc}. "
                                "Reply ONLY with valid JSON matching the schema."
                            ),
                        ),
                    ]
                }
            )
            repaired = self.generate(repair_req)
            return schema.model_validate_json(self._extract_json_payload(repaired.content))
