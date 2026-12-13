"""Gateway service: entry point forwarding /checkout to checkout service with X-Trace-Id."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request

from demo_app.services.common import (
    ConfigWatcher,
    apply_fault_switches,
    log_event,
    register_common_routes_and_middleware,
    setup_json_logger,
)

SERVICE_NAME = "gateway"
CONFIG_PATH = os.getenv("RCA_CONFIG_PATH", "/config/services.yaml")
CHECKOUT_URL = os.getenv("CHECKOUT_URL", "http://checkout:8000")

logger = setup_json_logger(SERVICE_NAME)
watcher = ConfigWatcher(SERVICE_NAME, CONFIG_PATH, logger)
http_client: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global http_client
    http_client = httpx.AsyncClient(timeout=5.0)
    watcher.start()
    yield
    await watcher.stop()
    if http_client is not None:
        await http_client.aclose()


app = FastAPI(title="RCA Demo - Gateway", lifespan=lifespan)
register_common_routes_and_middleware(app, SERVICE_NAME, logger, watcher)


@app.post("/checkout")
async def checkout(request: Request) -> dict:
    trace_id = getattr(request.state, "trace_id", "-")
    try:
        await apply_fault_switches(watcher.current)
    except RuntimeError as exc:
        log_event(
            logger,
            logging.ERROR,
            str(exc),
            trace_id=trace_id,
            config_version=watcher.config_version,
        )
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    body = await request.json()
    assert http_client is not None
    try:
        resp = await http_client.post(
            f"{CHECKOUT_URL}/process",
            json=body,
            headers={"X-Trace-Id": trace_id},
        )
    except httpx.HTTPError as exc:
        log_event(
            logger,
            logging.ERROR,
            f"checkout upstream error: {exc}",
            trace_id=trace_id,
            config_version=watcher.config_version,
        )
        raise HTTPException(status_code=502, detail=f"checkout unreachable: {exc}") from exc

    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)
    return resp.json()
