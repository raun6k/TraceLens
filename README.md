# TraceLens

**Distributed Trace Bottleneck Finder** — instruments a simulated microservices chain with OpenTelemetry, collects traces in Jaeger, and uses ML + LLM analysis to automatically pinpoint API bottlenecks.

---

## Architecture

```
Client
  │
  ▼
Gateway Service (FastAPI :8000)
  │  OpenTelemetry auto-instrumentation
  ▼
Order Service (FastAPI :8001)
  │  OpenTelemetry auto-instrumentation
  ▼
Inventory Service (FastAPI :8002)   ← injects ~20% slow DB queries (500ms+)
  │
  └──► OTel Collector (gRPC :4317)
            │
            ▼
         Jaeger (UI :16686, API :16686/api/traces)
            │
            ▼
    Bottleneck Analyzer CLI
      ├── trace_fetcher.py     – Jaeger HTTP API client
      ├── latency_analyzer.py  – p50/p95/p99 per operation, flags high-variance
      ├── anomaly_detector.py  – Isolation Forest on span duration vectors
      ├── llm_summarizer.py    – Natural-language summary via Ollama
      └── cli.py               – Unified CLI (argparse)
```

---

## Quick Start

### Prerequisites
- [Docker](https://docs.docker.com/get-docker/) & Docker Compose v2
- Python 3.11+
- *(Optional)* [Ollama](https://ollama.ai/) for AI summaries

### 1 — Start all infrastructure

```bash
docker compose up --build -d
```

This starts 5 containers: `gateway`, `order`, `inventory`, `otel-collector`, `jaeger`.

Verify everything is healthy:

```bash
curl http://localhost:8000/health   # {"status":"ok","service":"gateway"}
curl http://localhost:8001/health   # {"status":"ok","service":"order"}
curl http://localhost:8002/health   # {"status":"ok","service":"inventory"}
```

### 2 — Generate traffic

```bash
pip install aiohttp
python loadgen/generate_traffic.py -n 100 -c 10
```

Open the Jaeger UI at **http://localhost:16686** — you should see traces with 3+ spans each.

### 3 — Run the analyzer

```bash
pip install -r requirements-dev.txt

# Text report (default)
python -m analyzer.cli --service gateway --window 1h

# JSON output (pipeable to jq)
python -m analyzer.cli --service gateway --window 1h --format json | jq .

# Skip LLM summary
python -m analyzer.cli --service gateway --no-ai
```

### 4 — (Optional) AI summaries with Ollama

```bash
ollama pull mistral
ollama serve          # runs on localhost:11434
python -m analyzer.cli --service gateway --window 1h
```

---

## Example Output

```
── TraceLens Report — service: gateway ──────────────────────
  Traces analysed : 100
  Time window     : 3600s
  Anomalies found : 11

  Top operations by p99 latency:
    inventory::db-lookup                         p50=   42.3ms  p95=  821.5ms  p99=  987.1ms  n=100 ⚑ HIGH VARIANCE
    gateway::GET /order/{id}                     p50=   65.1ms  p95=  891.2ms  p99= 1003.4ms  n=100
    order::GET /order/{id}                       p50=   55.8ms  p95=  832.0ms  p99=  994.7ms  n=100

  Most anomalous traces:
    abc123def456789012…  total=1021.3ms  slowest=inventory::db-lookup (987.1ms)  score=-0.1823

  AI Root-Cause Summary:
    Primary bottleneck: inventory service, db-lookup operation.
    Root cause: Intermittent slow DB queries (~20% of requests exceed 500ms),
    consistent with table lock contention or missing index on the lookup column.
    Remediation: (1) Add an index on the queried column. (2) Set a query timeout
    and implement circuit-breaker logic in the Order service.
─────────────────────────────────────────────────────────────
```

---

## CLI Reference

| Flag | Default | Description |
|------|---------|-------------|
| `--service` | `gateway` | Service name to query in Jaeger |
| `--window` | `1h` | Time window (`15m`, `30m`, `1h`, `3h`, `24h`, or seconds) |
| `--format` | `text` | Output format: `text` or `json` |
| `--no-ai` | off | Skip Ollama LLM summary |
| `--limit` | `200` | Max traces to fetch |
| `--contamination` | `0.1` | Isolation Forest outlier fraction |

---

## Running Tests

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `JAEGER_API_URL` | `http://localhost:16686` | Jaeger HTTP API base URL |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://otel-collector:4317` | OTel Collector gRPC endpoint |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama API base URL |
| `OLLAMA_MODEL` | `mistral` | LLM model name |
| `SLOW_QUERY_PROBABILITY` | `0.2` | Fraction of inventory requests that are slow |

---

## Project Structure

```
TraceLens/
├── services/
│   ├── gateway/       FastAPI entry point (port 8000)
│   ├── order/         Order processing service (port 8001)
│   └── inventory/     Inventory service with simulated slow queries (port 8002)
├── analyzer/
│   ├── trace_fetcher.py
│   ├── latency_analyzer.py
│   ├── anomaly_detector.py
│   ├── llm_summarizer.py
│   └── cli.py
├── loadgen/
│   └── generate_traffic.py
├── tests/
│   ├── conftest.py
│   ├── test_analyzer.py
│   └── test_trace_fetcher.py
├── docker-compose.yml
├── otel-collector-config.yaml
├── requirements-dev.txt
└── agents.md
```
