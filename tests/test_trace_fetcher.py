"""Unit tests for trace_fetcher — Jaeger API response parsing."""

import pytest
from unittest.mock import patch, MagicMock

from analyzer.trace_fetcher import _parse_traces, _parse_spans, fetch_traces


MOCK_JAEGER_RESPONSE = {
    "data": [
        {
            "traceID": "abc123",
            "spans": [
                {
                    "spanID": "span001",
                    "traceID": "abc123",
                    "operationName": "GET /order/{id}",
                    "startTime": 1_700_000_000_000_000,
                    "duration": 120_000,
                    "processID": "p1",
                    "tags": [
                        {"key": "http.method", "value": "GET"},
                        {"key": "http.status_code", "value": 200},
                    ],
                    "references": [],
                },
                {
                    "spanID": "span002",
                    "traceID": "abc123",
                    "operationName": "db-lookup",
                    "startTime": 1_700_000_000_010_000,
                    "duration": 80_000,
                    "processID": "p2",
                    "tags": [{"key": "db.system", "value": "postgresql"}],
                    "references": [
                        {"refType": "CHILD_OF", "spanID": "span001", "traceID": "abc123"}
                    ],
                },
            ],
            "processes": {
                "p1": {"serviceName": "gateway"},
                "p2": {"serviceName": "inventory"},
            },
        }
    ]
}


class TestParseTraces:
    def test_returns_list(self):
        result = _parse_traces(MOCK_JAEGER_RESPONSE)
        assert isinstance(result, list)
        assert len(result) == 1

    def test_trace_id_extracted(self):
        result = _parse_traces(MOCK_JAEGER_RESPONSE)
        assert result[0]["trace_id"] == "abc123"

    def test_span_count(self):
        result = _parse_traces(MOCK_JAEGER_RESPONSE)
        assert len(result[0]["spans"]) == 2

    def test_duration_computed(self):
        result = _parse_traces(MOCK_JAEGER_RESPONSE)
        # span001: start=0, end=120_000; span002: start=10_000, end=90_000
        # trace end = max(120_000, 90_000) = 120_000; duration = 120_000 - 0 = 120_000
        assert result[0]["duration_us"] == 120_000

    def test_empty_data(self):
        assert _parse_traces({"data": []}) == []

    def test_trace_with_no_spans_skipped(self):
        raw = {"data": [{"traceID": "xyz", "spans": [], "processes": {}}]}
        assert _parse_traces(raw) == []


class TestParseSpans:
    def setup_method(self):
        self.raw_spans = MOCK_JAEGER_RESPONSE["data"][0]["spans"]
        self.processes = MOCK_JAEGER_RESPONSE["data"][0]["processes"]

    def test_span_fields_present(self):
        spans = _parse_spans(self.raw_spans, self.processes)
        required_keys = {"span_id", "trace_id", "operation_name", "service_name",
                         "start_time_us", "duration_us", "parent_span_id", "tags"}
        for span in spans:
            assert required_keys.issubset(span.keys())

    def test_service_name_resolved(self):
        spans = _parse_spans(self.raw_spans, self.processes)
        assert spans[0]["service_name"] == "gateway"
        assert spans[1]["service_name"] == "inventory"

    def test_operation_name(self):
        spans = _parse_spans(self.raw_spans, self.processes)
        assert spans[0]["operation_name"] == "GET /order/{id}"
        assert spans[1]["operation_name"] == "db-lookup"

    def test_duration_in_microseconds(self):
        spans = _parse_spans(self.raw_spans, self.processes)
        assert spans[0]["duration_us"] == 120_000
        assert spans[1]["duration_us"] == 80_000

    def test_parent_span_id_extracted(self):
        spans = _parse_spans(self.raw_spans, self.processes)
        assert spans[0]["parent_span_id"] is None        # root span
        assert spans[1]["parent_span_id"] == "span001"   # child span

    def test_tags_parsed(self):
        spans = _parse_spans(self.raw_spans, self.processes)
        assert spans[0]["tags"]["http.method"] == "GET"
        assert spans[1]["tags"]["db.system"] == "postgresql"

    def test_unknown_process_falls_back_to_unknown(self):
        spans = _parse_spans(self.raw_spans, {})  # empty processes
        for span in spans:
            assert span["service_name"] == "unknown"


class TestFetchTraces:
    def test_calls_jaeger_api(self):
        mock_response = MagicMock()
        mock_response.json.return_value = MOCK_JAEGER_RESPONSE
        mock_response.raise_for_status.return_value = None

        with patch("analyzer.trace_fetcher.requests.get", return_value=mock_response) as mock_get:
            result = fetch_traces("gateway", window_seconds=3600)

        mock_get.assert_called_once()
        call_kwargs = mock_get.call_args
        assert "gateway" in str(call_kwargs)
        assert len(result) == 1

    def test_raises_on_request_error(self):
        import requests as req
        with patch("analyzer.trace_fetcher.requests.get", side_effect=req.ConnectionError("refused")):
            with pytest.raises(req.ConnectionError):
                fetch_traces("gateway")
