"""Compute per-operation latency statistics and identify the critical path."""

import logging
from collections import defaultdict
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

# Flag operations whose p95 exceeds this multiple of p50
P95_P50_RATIO_THRESHOLD = 2.0


def analyze_latency(traces: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute p50/p95/p99 per operation and flag high-variance operations.

    Args:
        traces: Parsed trace list from trace_fetcher.fetch_traces.

    Returns:
        Dict with keys:
            - operations (dict[str, OperationStats])
            - flagged (list[str])  operation names exceeding variance threshold
            - critical_path (list[str])  operations with highest p99 latency
    """
    durations_by_op: dict[str, list[float]] = defaultdict(list)

    for trace in traces:
        for span in trace["spans"]:
            op = _canonical_op(span)
            durations_by_op[op].append(span["duration_us"] / 1000.0)  # → ms

    operations: dict[str, dict[str, float]] = {}
    flagged: list[str] = []

    for op, durations in durations_by_op.items():
        arr = np.array(durations)
        p50 = float(np.percentile(arr, 50))
        p95 = float(np.percentile(arr, 95))
        p99 = float(np.percentile(arr, 99))
        mean = float(np.mean(arr))
        count = len(arr)
        ratio = p95 / p50 if p50 > 0 else float("inf")

        operations[op] = {
            "p50_ms": round(p50, 2),
            "p95_ms": round(p95, 2),
            "p99_ms": round(p99, 2),
            "mean_ms": round(mean, 2),
            "count": count,
            "p95_p50_ratio": round(ratio, 2),
        }

        if ratio > P95_P50_RATIO_THRESHOLD:
            flagged.append(op)
            logger.info("Flagged high-variance operation: %s (p95/p50=%.2f)", op, ratio)

    critical_path = sorted(operations, key=lambda o: operations[o]["p99_ms"], reverse=True)[:5]

    return {
        "operations": operations,
        "flagged": flagged,
        "critical_path": critical_path,
    }


def _canonical_op(span: dict[str, Any]) -> str:
    """Build a unique operation key as 'service::operation'."""
    return f"{span['service_name']}::{span['operation_name']}"
