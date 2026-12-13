"""Payment service: validates and charges payment for an order."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request

from demo_app.services.common import (
    ConfigWatcher,
    apply_fault_switches,
    log_event,
    register_common_routes_and_middleware,
    setup_json_logger,
)

SERVICE_NAME = "payment"
CONFIG_PATH = os.getenv("RCA_CONFIG_PATH", "/config/services.yaml")
logger = setup_json_logger(SERVICE_NAME)
watcher = ConfigWatcher(SERVICE_NAME, CONFIG_PATH, logger)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    watcher.start()
    yield
    await watcher.stop()


app = FastAPI(title="RCA Demo - Payment", lifespan=lifespan)
register_common_routes_and_middleware(app, SERVICE_NAME, logger, watcher)


@app.post("/charge")
async def charge(request: Request) -> dict[str, str]:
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
    order_id = str(body.get("order_id", "unknown"))
    log_event(
        logger,
        logging.INFO,
        "payment charged",
        trace_id=trace_id,
        config_version=watcher.config_version,
        order_id=order_id,
    )
    return {"status": "charged", "order_id": order_id}
