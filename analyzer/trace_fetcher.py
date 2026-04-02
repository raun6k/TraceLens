"""Fetch and parse distributed traces from the Jaeger HTTP API."""

import os
import time
import logging
from typing import Any

import requests

logger = logging.getLogger(__name__)

JAEGER_API_URL = os.getenv("JAEGER_API_URL", "http://localhost:16686")


def fetch_traces(
    service: str,
    window_seconds: int = 3600,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Query Jaeger for recent traces from *service* within the past *window_seconds*.

    Args:
        service: The service name to query (e.g. "gateway").
        window_seconds: How far back in time to look for traces.
        limit: Maximum number of traces to return.

    Returns:
        A list of parsed trace dicts, each with keys:
            - trace_id (str)
            - spans (list[SpanDict])
            - duration_us (int)  total end-to-end trace duration in microseconds
    """
    end_us = int(time.time() * 1_000_000)
    start_us = end_us - window_seconds * 1_000_000

    url = f"{JAEGER_API_URL}/api/traces"
    params = {
        "service": service,
        "start": start_us,
        "end": end_us,
        "limit": limit,
    }

    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.error("Failed to fetch traces from Jaeger: %s", exc)
        raise

    raw = response.json()
    return _parse_traces(raw)


def _parse_traces(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Transform Jaeger API response into a clean list of trace dicts."""
    traces = []
    for raw_trace in raw.get("data", []):
        trace_id = raw_trace.get("traceID", "")
        spans = _parse_spans(raw_trace.get("spans", []), raw_trace.get("processes", {}))
        if not spans:
            continue
        start_times = [s["start_time_us"] for s in spans]
        end_times = [s["start_time_us"] + s["duration_us"] for s in spans]
        duration_us = max(end_times) - min(start_times) if end_times else 0
        traces.append(
            {
                "trace_id": trace_id,
                "spans": spans,
                "duration_us": duration_us,
            }
        )
    return traces


def _parse_spans(
    raw_spans: list[dict[str, Any]],
    processes: dict[str, Any],
) -> list[dict[str, Any]]:
    """Parse the spans list from a Jaeger trace response."""
    spans = []
    for raw_span in raw_spans:
        process_id = raw_span.get("processID", "")
        process = processes.get(process_id, {})
        service_name = process.get("serviceName", "unknown")

        tags = {t["key"]: t["value"] for t in raw_span.get("tags", [])}
        references = raw_span.get("references", [])
        parent_span_id = None
        for ref in references:
            if ref.get("refType") == "CHILD_OF":
                parent_span_id = ref.get("spanID")
                break

        spans.append(
            {
                "span_id": raw_span.get("spanID", ""),
                "trace_id": raw_span.get("traceID", ""),
                "operation_name": raw_span.get("operationName", ""),
                "service_name": service_name,
                "start_time_us": raw_span.get("startTime", 0),
                "duration_us": raw_span.get("duration", 0),
                "parent_span_id": parent_span_id,
                "tags": tags,
            }
        )
    return spans
