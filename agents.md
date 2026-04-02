# TraceLens - agents.md

## Project Overview
TraceLens is an observability tool that instruments a simulated microservices chain with OpenTelemetry, collects traces in Jaeger, and uses ML + LLM analysis to automatically find API bottlenecks.

## Architecture
- 3 FastAPI microservices: Gateway (8000), Order (8001), Inventory (8002)
- OTel Collector receives spans via gRPC on port 4317
- Jaeger stores traces, UI on port 16686, API on /api/traces
- Analyzer CLI fetches traces, runs stats + Isolation Forest, summarizes via Ollama

## Tech Constraints
- All free/local: no paid APIs, no cloud services
- LLM via Ollama (Mistral or Llama 3) on localhost:11434
- Docker Compose for all infrastructure
- Python 3.11+, pytest for testing

## Code Conventions
- Type hints on all function signatures
- Docstrings on all public functions
- Each module has a single responsibility
- CLI uses argparse with --service, --window, --format flags
- Tests use pytest with fixtures for mock trace data
- All config via environment variables (no hardcoded URLs)

## File Structure
```
services/         - FastAPI microservices (gateway, order, inventory)
analyzer/         - CLI tool (trace_fetcher, latency_analyzer, anomaly_detector, llm_summarizer)
loadgen/          - Traffic generator
tests/            - pytest unit tests
```

## Key Decisions
- Isolation Forest chosen over DBSCAN because it handles high-dimensional span vectors better and doesn't require epsilon tuning
- Jaeger over Zipkin because Jaeger's HTTP API is more query-friendly for programmatic access
- FastAPI over Flask for async support and auto-generated OpenAPI docs
