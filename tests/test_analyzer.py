"""Unit tests for latency_analyzer and anomaly_detector."""

import pytest

from analyzer.latency_analyzer import analyze_latency, _canonical_op
from analyzer.anomaly_detector import detect_anomalies


class TestCanonicalOp:
    def test_formats_correctly(self):
        span = {"service_name": "gateway", "operation_name": "GET /order/{id}"}
        assert _canonical_op(span) == "gateway::GET /order/{id}"


class TestAnalyzeLatency:
    def test_basic_percentiles(self, normal_traces):
        report = analyze_latency(normal_traces)
        ops = report["operations"]

        inv_op = "inventory::db-lookup"
        assert inv_op in ops
        stats = ops[inv_op]

        # All db-lookup spans are 40ms — so all percentiles should be ~40ms
        assert abs(stats["p50_ms"] - 40.0) < 1.0
        assert abs(stats["p95_ms"] - 40.0) < 1.0
        assert abs(stats["p99_ms"] - 40.0) < 1.0

    def test_count_is_correct(self, normal_traces):
        report = analyze_latency(normal_traces)
        # 10 traces × 1 db-lookup span each
        assert report["operations"]["inventory::db-lookup"]["count"] == 10

    def test_flags_high_variance_operations(self, traces_with_slow_inventory):
        report = analyze_latency(traces_with_slow_inventory)
        # The inventory db-lookup has a bimodal distribution → p95 >> 2×p50
        assert "inventory::db-lookup" in report["flagged"]

    def test_no_flags_on_uniform_latency(self, normal_traces):
        report = analyze_latency(normal_traces)
        # Uniform latency → p95/p50 ratio ≈ 1 → nothing flagged
        assert len(report["flagged"]) == 0

    def test_critical_path_ordering(self, traces_with_slow_inventory):
        report = analyze_latency(traces_with_slow_inventory)
        critical = report["critical_path"]
        # First entry should be the slowest by p99
        ops = report["operations"]
        p99_values = [ops[op]["p99_ms"] for op in critical]
        assert p99_values == sorted(p99_values, reverse=True)

    def test_empty_traces_returns_empty_operations(self):
        report = analyze_latency([])
        assert report["operations"] == {}
        assert report["flagged"] == []
        assert report["critical_path"] == []

    def test_p95_greater_than_p50(self, traces_with_slow_inventory):
        report = analyze_latency(traces_with_slow_inventory)
        for op, stats in report["operations"].items():
            assert stats["p95_ms"] >= stats["p50_ms"], f"{op}: p95 < p50"

    def test_p99_greater_than_p95(self, traces_with_slow_inventory):
        report = analyze_latency(traces_with_slow_inventory)
        for op, stats in report["operations"].items():
            assert stats["p99_ms"] >= stats["p95_ms"], f"{op}: p99 < p95"

    def test_known_percentile_values(self):
        """Manually verify p50/p95/p99 with known input data."""
        from tests.conftest import make_span, make_trace

        # 100 traces: 95 at 10ms, 5 at 100ms
        traces = []
        for i in range(100):
            dur = 100_000 if i >= 95 else 10_000
            span = make_span(f"s{i}", f"t{i}", "op", "svc", dur)
            traces.append(make_trace(f"t{i}", [span]))

        report = analyze_latency(traces)
        stats = report["operations"]["svc::op"]

        assert abs(stats["p50_ms"] - 10.0) < 1.0
        assert abs(stats["p95_ms"] - 10.0) < 5.0   # 95th percentile is boundary
        assert abs(stats["p99_ms"] - 100.0) < 5.0


class TestAnomalyDetector:
    def test_detects_slow_traces(self, traces_with_slow_inventory):
        anomalies = detect_anomalies(traces_with_slow_inventory, contamination=0.2)
        # Slow traces are 10 out of 50; with contamination=0.2 they should be flagged
        assert len(anomalies) > 0

    def test_slowest_span_identified(self, traces_with_slow_inventory):
        anomalies = detect_anomalies(traces_with_slow_inventory, contamination=0.2)
        for a in anomalies:
            ss = a["slowest_span"]
            # The slowest span in each anomaly should be the inventory db-lookup
            assert ss["service_name"] == "inventory"
            assert ss["operation_name"] == "db-lookup"

    def test_anomaly_score_present(self, traces_with_slow_inventory):
        anomalies = detect_anomalies(traces_with_slow_inventory, contamination=0.1)
        for a in anomalies:
            assert "anomaly_score" in a
            assert isinstance(a["anomaly_score"], float)

    def test_returns_empty_on_insufficient_data(self):
        from tests.conftest import make_span, make_trace
        single = [make_trace("t0", [make_span("s0", "t0", "op", "svc", 10_000)])]
        result = detect_anomalies(single)
        assert result == []

    def test_anomalies_sorted_most_anomalous_first(self, traces_with_slow_inventory):
        anomalies = detect_anomalies(traces_with_slow_inventory, contamination=0.2)
        scores = [a["anomaly_score"] for a in anomalies]
        assert scores == sorted(scores)  # most negative (anomalous) first

    def test_uniform_traces_produce_fewer_anomalies(self, normal_traces):
        # 10 uniform traces: with contamination=0.1 we expect at most 1 anomaly
        anomalies = detect_anomalies(normal_traces, contamination=0.1)
        assert len(anomalies) <= 1
