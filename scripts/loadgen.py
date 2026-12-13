"""Steady concurrent load generator against gateway /checkout."""

from __future__ import annotations

import argparse
import asyncio
import time

import httpx


async def _worker(
    client: httpx.AsyncClient,
    url: str,
    stop_at: float,
    stats: dict[str, int],
    worker_id: int,
) -> None:
    counter = 0
    while time.monotonic() < stop_at:
        counter += 1
        try:
            resp = await client.post(
                f"{url}/checkout",
                json={"order_id": f"ord-{worker_id}-{counter}", "item_id": "sku-1"},
            )
            if resp.status_code < 400:
                stats["ok"] += 1
            else:
                stats["err"] += 1
        except Exception:  # noqa: BLE001
            stats["err"] += 1
        await asyncio.sleep(0.1)


async def run_load(url: str, duration_s: int, concurrency: int) -> dict[str, int]:
    stats = {"ok": 0, "err": 0}
    stop_at = time.monotonic() + duration_s
    async with httpx.AsyncClient(timeout=5.0) as client:
        tasks = [
            asyncio.create_task(_worker(client, url, stop_at, stats, i))
            for i in range(concurrency)
        ]
        await asyncio.gather(*tasks)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Send steady traffic to RCA demo gateway.")
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--concurrency", type=int, default=5)
    args = parser.parse_args()

    result = asyncio.run(run_load(args.url, args.duration, args.concurrency))
    print(f"Load finished: ok={result['ok']} err={result['err']}")


if __name__ == "__main__":
    main()
