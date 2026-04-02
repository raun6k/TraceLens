"""Detect anomalous traces using scikit-learn's Isolation Forest."""

import logging
from typing import Any

import numpy as np
from sklearn.ensemble import IsolationForest

logger = logging.getLogger(__name__)

# Isolation Forest contamination — expected fraction of outliers
CONTAMINATION = float.__new__(float)  # resolved at call time via parameter


def detect_anomalies(
    traces: list[dict[str, Any]],
    contamination: float = 0.1,
    random_state: int = 42,
) -> list[dict[str, Any]]:
    """Run Isolation Forest over per-trace span duration vectors.

    Each trace becomes a feature vector: one dimension per unique operation,
    populated with that operation's total duration (microseconds) within the trace.
    Missing operations are zero-filled.

    Args:
        traces: Parsed trace list from trace_fetcher.fetch_traces.
        contamination: Expected fraction of anomalous traces (0, 0.5].
        random_state: RNG seed for reproducibility.

    Returns:
        List of anomalous trace dicts, each augmented with:
            - anomaly_score (float)  Isolation Forest decision score (more negative = more anomalous)
            - slowest_span (SpanDict)  the span with the highest duration in that trace
    """
    if len(traces) < 2:
        logger.warning("Not enough traces (%d) to run anomaly detection.", len(traces))
        return []

    all_ops = _collect_all_ops(traces)
    op_index = {op: i for i, op in enumerate(sorted(all_ops))}
    n_features = len(op_index)

    X = np.zeros((len(traces), n_features))
    for row, trace in enumerate(traces):
        for span in trace["spans"]:
            op = f"{span['service_name']}::{span['operation_name']}"
            col = op_index.get(op)
            if col is not None:
                X[row, col] += span["duration_us"]

    clf = IsolationForest(contamination=contamination, random_state=random_state)
    labels = clf.fit_predict(X)        # -1 = anomaly, 1 = normal
    scores = clf.decision_function(X)  # more negative = more anomalous

    anomalies = []
    for idx, (label, score) in enumerate(zip(labels, scores)):
        if label == -1:
            trace = traces[idx]
            slowest = max(trace["spans"], key=lambda s: s["duration_us"])
            anomalies.append(
                {
                    **trace,
                    "anomaly_score": round(float(score), 6),
                    "slowest_span": slowest,
                }
            )

    anomalies.sort(key=lambda t: t["anomaly_score"])  # most anomalous first
    logger.info("Detected %d anomalous traces out of %d.", len(anomalies), len(traces))
    return anomalies


def _collect_all_ops(traces: list[dict[str, Any]]) -> set[str]:
    """Collect every unique 'service::operation' key across all traces."""
    ops: set[str] = set()
    for trace in traces:
        for span in trace["spans"]:
            ops.add(f"{span['service_name']}::{span['operation_name']}")
    return ops
