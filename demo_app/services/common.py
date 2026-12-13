"""Shared logging, Prometheus metrics, trace propagation, fault switches, and config hot-reload."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import random
import threading
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel

LOG_MAX_BYTES = 20 * 1024 * 1024  # 20 MB cap per service
LOG_BACKUP_COUNT = 1
MAX_MEMORY_LEAK_MB = 96  # Hard cap strictly below 128m container mem_limit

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
SIMULATED_MEMORY_LEAK_BYTES = Gauge(
    "simulated_memory_leak_bytes",
    "Bounded memory currently held by simulated leak fault switch",
    ["service"],
)


class FaultSwitchError(RuntimeError):
    """Controlled fault raised by active fault switches and rendered as HTTP 5xx."""

    def __init__(self, message: str, *, status_code: int = 500, error_type: str = "FaultError"):
        super().__init__(message)
        self.status_code = status_code
        self.error_type = error_type


class ServiceFaultConfig(BaseModel):
    """Per-service fault-switch configuration loaded from services.yaml."""

    pool_size: int = 5
    added_latency_ms: int = 0
    error_rate: float = 0.0
    crash: bool = False
    memory_leak_mb: int = 0
    bad_dependency_url: str = ""
    deploy_version: str = "v1.0.0"


class BoundedMemoryLeaker:
    """Allocates bounded memory up to MAX_MEMORY_LEAK_MB and releases on revert."""

    def __init__(self, service_name: str, hard_cap_mb: int = MAX_MEMORY_LEAK_MB) -> None:
        self.service_name = service_name
        self.hard_cap_mb = hard_cap_mb
        self._lock = threading.Lock()
        self._allocated_mb = 0
        self._buffer: bytearray | None = None

    @property
    def allocated_mb(self) -> int:
        return self._allocated_mb

    def set_target_mb(self, requested_mb: int) -> int:
        capped = max(0, min(requested_mb, self.hard_cap_mb))
        with self._lock:
            if capped == self._allocated_mb:
                return capped
            if capped == 0:
                self._buffer = None
                self._allocated_mb = 0
                SIMULATED_MEMORY_LEAK_BYTES.labels(service=self.service_name).set(0)
                return 0
            buf = bytearray(capped * 1024 * 1024)
            # Touch one byte per 4 KiB page so RSS reflects the bounded allocation
            for offset in range(0, len(buf), 4096):
                buf[offset] = 1
            self._buffer = buf
            self._allocated_mb = capped
            SIMULATED_MEMORY_LEAK_BYTES.labels(service=self.service_name).set(len(buf))
            return capped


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
        manage_memory_leak: bool = True,
    ) -> None:
        self.service_name = service_name
        self.config_path = Path(config_path)
        self.logger = logger
        self.poll_interval_s = poll_interval_s
        self.on_reload = on_reload
        self.manage_memory_leak = manage_memory_leak
        self.leaker = BoundedMemoryLeaker(service_name)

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
            crash=new_cfg.crash,
            memory_leak_mb=new_cfg.memory_leak_mb,
            bad_dependency_url=new_cfg.bad_dependency_url,
            deploy_version=new_cfg.deploy_version,
        )
        if self.manage_memory_leak:
            allocated = self.leaker.set_target_mb(new_cfg.memory_leak_mb)
            if allocated > 0:
                log_event(
                    self.logger,
                    logging.WARNING,
                    "bounded memory leak active",
                    config_version=new_version,
                    requested_mb=new_cfg.memory_leak_mb,
                    allocated_mb=allocated,
                    hard_cap_mb=self.leaker.hard_cap_mb,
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
        self.leaker.set_target_mb(0)


async def apply_fault_switches(
    cfg: ServiceFaultConfig,
    *,
    has_http_downstream: bool = False,
) -> None:
    """Apply all Phase 1A + 1B fault switches consistently."""
    if cfg.crash:
        raise FaultSwitchError(
            "service down: simulated crash active",
            status_code=503,
            error_type="ServiceDownError",
        )
    if cfg.memory_leak_mb >= 64:
        # High bounded leak triggers memory pressure / OOM failure signal even before cgroup OOM
        raise FaultSwitchError(
            f"out of memory: bounded leak at {min(cfg.memory_leak_mb, MAX_MEMORY_LEAK_MB)}MB",
            status_code=503,
            error_type="MemoryExhaustedError",
        )
    if cfg.bad_dependency_url and not has_http_downstream:
        raise FaultSwitchError(
            f"bad dependency unreachable: {cfg.bad_dependency_url}",
            status_code=502,
            error_type="BadDependencyError",
        )
    if cfg.added_latency_ms > 0:
        await asyncio.sleep(cfg.added_latency_ms / 1000.0)
    if cfg.error_rate > 0.0 and random.random() < cfg.error_rate:
        raise FaultSwitchError(
            f"Injected fault error (error_rate={cfg.error_rate})",
            status_code=500,
            error_type="InjectedFaultError",
        )


def register_common_routes_and_middleware(
    app: FastAPI,
    service_name: str,
    logger: logging.Logger,
    watcher: ConfigWatcher,
) -> None:
    """Attach trace_id propagation, fault handler, Prometheus metrics, /health, and /metrics."""

    @app.exception_handler(FaultSwitchError)
    async def fault_switch_handler(request: Request, exc: FaultSwitchError) -> JSONResponse:
        trace_id = getattr(request.state, "trace_id", "-")
        log_event(
            logger,
            logging.ERROR,
            str(exc),
            trace_id=trace_id,
            config_version=watcher.config_version,
            error_type=exc.error_type,
            deploy_version=watcher.current.deploy_version,
        )
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})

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
    async def health() -> JSONResponse:
        if watcher.current.crash:
            return JSONResponse(
                status_code=503,
                content={
                    "status": "down",
                    "service": service_name,
                    "config_version": watcher.config_version,
                },
            )
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "service": service_name,
                "config_version": watcher.config_version,
                "deploy_version": watcher.current.deploy_version,
            },
        )

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
