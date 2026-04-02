"""Shared pytest fixtures for TraceLens tests."""

import pytest


def make_span(
    span_id: str,
    trace_id: str,
    operation: str,
    service: str,
    duration_us: int,
    start_time_us: int = 1_000_000,
    parent_span_id: str | None = None,
) -> dict:
    return {
        "span_id": span_id,
        "trace_id": trace_id,
        "operation_name": operation,
        "service_name": service,
        "start_time_us": start_time_us,
        "duration_us": duration_us,
        "parent_span_id": parent_span_id,
        "tags": {},
    }


def make_trace(trace_id: str, spans: list[dict]) -> dict:
    start_times = [s["start_time_us"] for s in spans]
    end_times = [s["start_time_us"] + s["duration_us"] for s in spans]
    return {
        "trace_id": trace_id,
        "spans": spans,
        "duration_us": max(end_times) - min(start_times),
    }


@pytest.fixture
def normal_traces():
    """Ten traces where all spans have predictable normal latency (~50ms each)."""
    traces = []
    for i in range(10):
        tid = f"trace{i:04d}"
        spans = [
            make_span(f"s{i}a", tid, "GET /order/{id}", "gateway", 60_000),
            make_span(f"s{i}b", tid, "GET /order/{id}", "order", 50_000),
            make_span(f"s{i}c", tid, "db-lookup", "inventory", 40_000),
        ]
        traces.append(make_trace(tid, spans))
    return traces


@pytest.fixture
def traces_with_slow_inventory():
    """Traces where ~20% have a very slow inventory db-lookup (800ms)."""
    traces = []
    for i in range(50):
        tid = f"trace{i:04d}"
        is_slow = i % 5 == 0  # 20% slow
        inv_duration = 800_000 if is_slow else 45_000
        spans = [
            make_span(f"s{i}a", tid, "GET /order/{id}", "gateway", 60_000 + inv_duration // 10),
            make_span(f"s{i}b", tid, "GET /order/{id}", "order", 55_000),
            make_span(f"s{i}c", tid, "db-lookup", "inventory", inv_duration),
        ]
        traces.append(make_trace(tid, spans))
    return traces
