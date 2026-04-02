"""Generate natural-language bottleneck summaries via Ollama."""

import json
import logging
import os
from typing import Any

import requests

logger = logging.getLogger(__name__)

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "mistral")


def summarize(
    latency_report: dict[str, Any],
    anomalies: list[dict[str, Any]],
    service: str,
) -> str:
    """Ask Ollama to produce a root-cause bottleneck summary.

    Args:
        latency_report: Output from latency_analyzer.analyze_latency.
        anomalies: Output from anomaly_detector.detect_anomalies.
        service: The service name that was analysed.

    Returns:
        A natural-language summary string from the LLM, or an error message
        if Ollama is unreachable.
    """
    prompt = _build_prompt(latency_report, anomalies, service)

    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
    }

    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/generate",
            json=payload,
            timeout=60,
        )
        response.raise_for_status()
        data = response.json()
        return data.get("response", "").strip()
    except requests.ConnectionError:
        return (
            "[AI summary unavailable — Ollama is not running. "
            "Start it with: ollama serve]"
        )
    except requests.RequestException as exc:
        logger.error("Ollama request failed: %s", exc)
        return f"[AI summary error: {exc}]"


def _build_prompt(
    latency_report: dict[str, Any],
    anomalies: list[dict[str, Any]],
    service: str,
) -> str:
    """Construct a structured prompt for the LLM."""
    ops = latency_report.get("operations", {})
    flagged = latency_report.get("flagged", [])
    critical_path = latency_report.get("critical_path", [])

    # Summarise top-5 slowest operations for the prompt
    top_ops = []
    for op in critical_path[:5]:
        stats = ops.get(op, {})
        top_ops.append(
            f"  - {op}: p50={stats.get('p50_ms')}ms "
            f"p95={stats.get('p95_ms')}ms "
            f"p99={stats.get('p99_ms')}ms "
            f"(p95/p50 ratio={stats.get('p95_p50_ratio')})"
        )

    # Summarise anomalies
    anomaly_lines = []
    for a in anomalies[:3]:
        ss = a.get("slowest_span", {})
        anomaly_lines.append(
            f"  - trace {a['trace_id'][:16]}…: "
            f"slowest span={ss.get('service_name')}::{ss.get('operation_name')} "
            f"({ss.get('duration_us', 0) / 1000:.1f}ms), "
            f"anomaly_score={a['anomaly_score']}"
        )

    prompt = f"""You are an expert SRE analysing distributed trace data.

Service analysed: {service}
Total operations tracked: {len(ops)}
High-variance operations (p95 > 2× p50): {', '.join(flagged) if flagged else 'none'}
Anomalous traces detected: {len(anomalies)}

Top slowest operations:
{chr(10).join(top_ops) if top_ops else '  (no data)'}

Most anomalous traces:
{chr(10).join(anomaly_lines) if anomaly_lines else '  (none)'}

Based on the above data:
1. Identify the primary bottleneck service and operation.
2. Suggest the most likely root cause (e.g. slow DB query, external call, resource contention).
3. Recommend 1-2 actionable remediation steps.

Keep your response concise (under 200 words)."""

    return prompt
