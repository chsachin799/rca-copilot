"""Shared logging, Prometheus metrics, trace propagation, and config hot-reload."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import random
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel

LOG_MAX_BYTES = 20 * 1024 * 1024  # 20 MB cap per service
LOG_BACKUP_COUNT = 1

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["service", "method", "path", "status"],
)
HTTP_REQUEST_ERRORS_TOTAL = Counter(
    "http_request_errors_total",
    "Total HTTP error responses (5xx)",
    ["service", "method", "path", "error_type"],
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["service", "method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)


class ServiceFaultConfig(BaseModel):
    """Per-service fault-switch configuration loaded from services.yaml."""

    pool_size: int = 5
    added_latency_ms: int = 0
    error_rate: float = 0.0
    # Phase 1B stubs (not active in Phase 1A)
    crash: bool = False
    memory_leak_mb: int = 0
    bad_dependency_url: str = ""


class JsonLineFormatter(logging.Formatter):
    """Format log records as single-line JSON with required RCA fields."""

    def __init__(self, service_name: str) -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "service": self.service_name,
            "level": record.levelname,
            "msg": record.getMessage(),
            "trace_id": getattr(record, "trace_id", "-"),
            "config_version": getattr(record, "config_version", "unknown"),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            for k, v in extra.items():
                if k not in payload:
                    payload[k] = v
        return json.dumps(payload, default=str)


def setup_json_logger(service_name: str, log_dir: str | Path | None = None) -> logging.Logger:
    """Create a rotating JSONL logger (20 MB cap) + stdout logger."""
    logger = logging.getLogger(f"rca.{service_name}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.handlers.clear()

    formatter = JsonLineFormatter(service_name)

    target_dir = Path(log_dir or os.getenv("RCA_LOG_DIR", "logs"))
    target_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        target_dir / f"{service_name}.jsonl",
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    return logger


def log_event(
    logger: logging.Logger,
    level: int,
    msg: str,
    *,
    trace_id: str = "-",
    config_version: str = "unknown",
    **extra: Any,
) -> None:
    """Emit a structured JSONL log event."""
    logger.log(
        level,
        msg,
        extra={
            "trace_id": trace_id,
            "config_version": config_version,
            "extra_fields": extra,
        },
    )


def read_git_head_sha(config_repo_dir: Path) -> str:
    """Read current short commit SHA from a git repo without spawning git."""
    git_dir = config_repo_dir / ".git"
    head_file = git_dir / "HEAD"
    if not head_file.exists():
        return "unknown"
    head_val = head_file.read_text(encoding="utf-8").strip()
    if head_val.startswith("ref: "):
        ref_path = git_dir / head_val[5:].strip()
        if ref_path.exists():
            return ref_path.read_text(encoding="utf-8").strip()[:7]
        packed_refs = git_dir / "packed-refs"
        if packed_refs.exists():
            ref_name = head_val[5:].strip()
            for line in packed_refs.read_text(encoding="utf-8").splitlines():
                if not line.startswith("#") and line.endswith(f" {ref_name}"):
                    return line.split()[0][:7]
        return "unknown"
    return head_val[:7]


class ConfigWatcher:
    """Polls services.yaml every 2s using a SHA-256 content hash (safe on Windows bind mounts)."""

    def __init__(
        self,
        service_name: str,
        config_path: str | Path,
        logger: logging.Logger,
        poll_interval_s: float = 2.0,
        on_reload: Callable[[ServiceFaultConfig, str], None] | None = None,
    ) -> None:
        self.service_name = service_name
        self.config_path = Path(config_path)
        self.logger = logger
        self.poll_interval_s = poll_interval_s
        self.on_reload = on_reload

        self.current: ServiceFaultConfig = ServiceFaultConfig()
        self.config_version: str = "unknown"
        self._last_hash: str | None = None
        self._task: asyncio.Task[None] | None = None

    def load_once(self) -> bool:
        """Read config file; return True if content hash changed."""
        if not self.config_path.exists():
            return False
        raw = self.config_path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest == self._last_hash:
            return False

        parsed = yaml.safe_load(raw.decode("utf-8")) or {}
        svc_data = (parsed.get("services") or {}).get(self.service_name) or {}
        new_cfg = ServiceFaultConfig.model_validate(svc_data)
        new_version = read_git_head_sha(self.config_path.parent)

        self._last_hash = digest
        self.current = new_cfg
        self.config_version = new_version

        log_event(
            self.logger,
            logging.INFO,
            "config reloaded",
            config_version=new_version,
            pool_size=new_cfg.pool_size,
            added_latency_ms=new_cfg.added_latency_ms,
            error_rate=new_cfg.error_rate,
        )
        if self.on_reload is not None:
            self.on_reload(new_cfg, new_version)
        return True

    async def _loop(self) -> None:
        while True:
            try:
                self.load_once()
            except Exception as exc:  # noqa: BLE001
                log_event(
                    self.logger,
                    logging.ERROR,
                    "config reload failed",
                    config_version=self.config_version,
                    error=str(exc),
                )
            await asyncio.sleep(self.poll_interval_s)

    def start(self) -> None:
        self.load_once()
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None


async def apply_fault_switches(cfg: ServiceFaultConfig) -> None:
    """Apply Phase 1A switches (added_latency_ms, error_rate); Phase 1B switches are stubs."""
    # TODO(Phase 1B): implement crash, memory_leak_mb (bounded), and bad_dependency_url
    if cfg.crash:
        pass  # TODO(Phase 1B): controlled crash
    if cfg.memory_leak_mb > 0:
        pass  # TODO(Phase 1B): bounded allocation capped below container mem_limit
    if cfg.bad_dependency_url:
        pass  # TODO(Phase 1B): override downstream dependency URL

    if cfg.added_latency_ms > 0:
        await asyncio.sleep(cfg.added_latency_ms / 1000.0)
    if cfg.error_rate > 0.0 and random.random() < cfg.error_rate:
        raise RuntimeError(f"Injected fault error (error_rate={cfg.error_rate})")


def register_common_routes_and_middleware(
    app: FastAPI,
    service_name: str,
    logger: logging.Logger,
    watcher: ConfigWatcher,
) -> None:
    """Attach trace_id propagation, Prometheus metrics, /health, and /metrics."""

    @app.middleware("http")
    async def observability_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.url.path in ("/metrics", "/health"):
            return await call_next(request)

        trace_id = request.headers.get("X-Trace-Id") or uuid.uuid4().hex[:16]
        request.state.trace_id = trace_id
        start = time.perf_counter()
        status_code = 500
        error_type = ""

        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Trace-Id"] = trace_id
            return response
        except Exception as exc:  # noqa: BLE001
            error_type = type(exc).__name__
            HTTP_REQUEST_ERRORS_TOTAL.labels(
                service=service_name,
                method=request.method,
                path=request.url.path,
                error_type=error_type,
            ).inc()
            log_event(
                logger,
                logging.ERROR,
                f"unhandled error: {exc}",
                trace_id=trace_id,
                config_version=watcher.config_version,
                method=request.method,
                path=request.url.path,
                error_type=error_type,
            )
            raise
        finally:
            elapsed = time.perf_counter() - start
            HTTP_REQUESTS_TOTAL.labels(
                service=service_name,
                method=request.method,
                path=request.url.path,
                status=str(status_code),
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                service=service_name,
                method=request.method,
                path=request.url.path,
            ).observe(elapsed)
            if status_code >= 500 and not error_type:
                HTTP_REQUEST_ERRORS_TOTAL.labels(
                    service=service_name,
                    method=request.method,
                    path=request.url.path,
                    error_type=f"http_{status_code}",
                ).inc()
            log_event(
                logger,
                logging.ERROR if status_code >= 500 else logging.INFO,
                "request completed",
                trace_id=trace_id,
                config_version=watcher.config_version,
                method=request.method,
                path=request.url.path,
                status_code=status_code,
                latency_ms=round(elapsed * 1000, 2),
            )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": service_name, "config_version": watcher.config_version}

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
