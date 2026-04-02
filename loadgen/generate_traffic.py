"""Load generator — sends concurrent requests to the Gateway service."""

import argparse
import asyncio
import logging
import os
import random
import time
from typing import Any

import aiohttp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://localhost:8000")


async def send_request(
    session: aiohttp.ClientSession,
    order_id: int,
    results: list[dict[str, Any]],
    gateway_url: str,
) -> None:
    """Send a single GET /order/{order_id} request and record the result."""
    url = f"{gateway_url}/order/{order_id}"
    start = time.monotonic()
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            elapsed_ms = (time.monotonic() - start) * 1000
            body = await resp.json()
            results.append(
                {
                    "order_id": order_id,
                    "status_code": resp.status,
                    "latency_ms": round(elapsed_ms, 2),
                    "ok": resp.status == 200,
                }
            )
            if resp.status != 200:
                logger.warning("order_id=%d → HTTP %d", order_id, resp.status)
    except Exception as exc:
        elapsed_ms = (time.monotonic() - start) * 1000
        logger.error("order_id=%d failed after %.1fms: %s", order_id, elapsed_ms, exc)
        results.append({"order_id": order_id, "status_code": 0, "latency_ms": round(elapsed_ms, 2), "ok": False})


async def run_load(
    n_requests: int,
    concurrency: int,
    delay_between_batches_ms: float,
    gateway_url: str = GATEWAY_URL,
) -> None:
    """Send *n_requests* requests with *concurrency* parallel workers."""
    results: list[dict[str, Any]] = []
    semaphore = asyncio.Semaphore(concurrency)

    async def bounded(order_id: int) -> None:
        async with semaphore:
            await send_request(session, order_id, results, gateway_url)
            if delay_between_batches_ms > 0:
                await asyncio.sleep(delay_between_batches_ms / 1000.0)

    connector = aiohttp.TCPConnector(limit=concurrency)
    async with aiohttp.ClientSession(connector=connector) as session:
        order_ids = [random.randint(1, 1000) for _ in range(n_requests)]
        tasks = [asyncio.create_task(bounded(oid)) for oid in order_ids]

        logger.info("Sending %d requests (concurrency=%d) …", n_requests, concurrency)
        start_all = time.monotonic()
        await asyncio.gather(*tasks)
        total_s = time.monotonic() - start_all

    ok = sum(1 for r in results if r["ok"])
    latencies = [r["latency_ms"] for r in results if r["ok"]]
    latencies.sort()

    print("\n── Load Generation Summary ──────────────────────────────────")
    print(f"  Requests sent   : {n_requests}")
    print(f"  Successful      : {ok} ({100 * ok / n_requests:.1f}%)")
    print(f"  Total time      : {total_s:.2f}s  (throughput: {n_requests / total_s:.1f} req/s)")
    if latencies:
        p50 = latencies[len(latencies) // 2]
        p95 = latencies[int(len(latencies) * 0.95)]
        p99 = latencies[int(len(latencies) * 0.99)]
        print(f"  Latency p50/p95/p99 : {p50:.0f}ms / {p95:.0f}ms / {p99:.0f}ms")
    print("────────────────────────────────────────────────────────────\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="TraceLens load generator")
    parser.add_argument("-n", "--requests", type=int, default=100, help="Number of requests (default: 100)")
    parser.add_argument("-c", "--concurrency", type=int, default=10, help="Concurrent workers (default: 10)")
    parser.add_argument("--delay", type=float, default=0.0, help="Delay between requests per worker in ms (default: 0)")
    parser.add_argument("--url", default=GATEWAY_URL, help=f"Gateway base URL (default: {GATEWAY_URL})")
    args = parser.parse_args()

    asyncio.run(run_load(args.requests, args.concurrency, args.delay, args.url))


if __name__ == "__main__":
    main()
