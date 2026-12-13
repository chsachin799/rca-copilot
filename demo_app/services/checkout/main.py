"""Checkout service: calls payment & inventory and writes order to Postgres using a sized pool."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from psycopg_pool import ConnectionPool, PoolTimeout

from demo_app.services.common import (
    ConfigWatcher,
    ServiceFaultConfig,
    apply_fault_switches,
    log_event,
    register_common_routes_and_middleware,
    setup_json_logger,
)

SERVICE_NAME = "checkout"
CONFIG_PATH = os.getenv("RCA_CONFIG_PATH", "/config/services.yaml")
PAYMENT_URL = os.getenv("PAYMENT_URL", "http://payment:8000")
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://inventory:8000")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://rca:rca@postgres:5432/rca_copilot")

logger = setup_json_logger(SERVICE_NAME)
_pool_lock = threading.Lock()
_db_pool: ConnectionPool | None = None
_current_pool_size: int = 0
http_client: httpx.AsyncClient | None = None


def _rebuild_pool(new_size: int) -> None:
    global _db_pool, _current_pool_size
    bounded = max(1, new_size)
    with _pool_lock:
        if _db_pool is not None and bounded == _current_pool_size:
            return
        old_pool = _db_pool
        _db_pool = ConnectionPool(
            conninfo=DATABASE_URL,
            min_size=1,
            max_size=bounded,
            timeout=0.35,
            open=True,
        )
        _current_pool_size = bounded
        if old_pool is not None:
            old_pool.close()


def _on_config_reload(cfg: ServiceFaultConfig, _version: str) -> None:
    _rebuild_pool(cfg.pool_size)


watcher = ConfigWatcher(SERVICE_NAME, CONFIG_PATH, logger, on_reload=_on_config_reload)


def _init_db_table() -> None:
    with _pool_lock:
        pool = _db_pool
    if pool is None:
        return
    with pool.connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS demo_orders (
                id SERIAL PRIMARY KEY,
                order_id TEXT NOT NULL,
                trace_id TEXT NOT NULL,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
            """
        )
        conn.commit()


def _record_order_sync(order_id: str, trace_id: str) -> None:
    with _pool_lock:
        pool = _db_pool
    if pool is None:
        raise RuntimeError("DB pool not initialized")
    with pool.connection() as conn:
        # Hold connection briefly so pool_size=1 under concurrent load triggers real PoolTimeout
        conn.execute("SELECT pg_sleep(0.2)")
        conn.execute(
            "INSERT INTO demo_orders (order_id, trace_id) VALUES (%s, %s)",
            (order_id, trace_id),
        )
        conn.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global http_client
    http_client = httpx.AsyncClient(timeout=5.0)
    watcher.start()
    _rebuild_pool(watcher.current.pool_size)
    _init_db_table()
    yield
    await watcher.stop()
    if http_client is not None:
        await http_client.aclose()
    with _pool_lock:
        if _db_pool is not None:
            _db_pool.close()


app = FastAPI(title="RCA Demo - Checkout", lifespan=lifespan)
register_common_routes_and_middleware(app, SERVICE_NAME, logger, watcher)


@app.post("/process")
async def process_checkout(request: Request) -> dict[str, str]:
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
    order_id = str(body.get("order_id", "ord-1"))
    item_id = str(body.get("item_id", "sku-1"))

    try:
        await asyncio.to_thread(_record_order_sync, order_id, trace_id)
    except PoolTimeout as exc:
        log_event(
            logger,
            logging.ERROR,
            f"db pool exhausted: {exc}",
            trace_id=trace_id,
            config_version=watcher.config_version,
            pool_size=_current_pool_size,
        )
        raise HTTPException(status_code=503, detail=f"DB PoolTimeout: {exc}") from exc

    assert http_client is not None
    try:
        inv_resp, pay_resp = await asyncio.gather(
            http_client.post(
                f"{INVENTORY_URL}/reserve",
                json={"item_id": item_id},
                headers={"X-Trace-Id": trace_id},
            ),
            http_client.post(
                f"{PAYMENT_URL}/charge",
                json={"order_id": order_id},
                headers={"X-Trace-Id": trace_id},
            ),
        )
    except httpx.HTTPError as exc:
        log_event(
            logger,
            logging.ERROR,
            f"downstream request error: {exc}",
            trace_id=trace_id,
            config_version=watcher.config_version,
        )
        raise HTTPException(status_code=502, detail=f"Downstream unreachable: {exc}") from exc

    if inv_resp.status_code >= 400 or pay_resp.status_code >= 400:
        raise HTTPException(status_code=502, detail="Downstream payment/inventory failure")

    return {"status": "completed", "order_id": order_id, "trace_id": trace_id}
