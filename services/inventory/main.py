import os
import random
import time
import logging

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

OTEL_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4317")
SERVICE_NAME = "inventory"

# ~20% of requests trigger a slow query
SLOW_QUERY_PROBABILITY = float(os.getenv("SLOW_QUERY_PROBABILITY", "0.2"))
SLOW_QUERY_MIN_MS = float(os.getenv("SLOW_QUERY_MIN_MS", "500"))
SLOW_QUERY_MAX_MS = float(os.getenv("SLOW_QUERY_MAX_MS", "1200"))
NORMAL_MIN_MS = float(os.getenv("NORMAL_MIN_MS", "10"))
NORMAL_MAX_MS = float(os.getenv("NORMAL_MAX_MS", "80"))


def setup_tracing() -> None:
    """Configure OpenTelemetry tracing with OTLP gRPC exporter."""
    resource = Resource.create({"service.name": SERVICE_NAME})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=OTEL_ENDPOINT, insecure=True)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)


setup_tracing()

app = FastAPI(title="Inventory Service", version="1.0.0")
FastAPIInstrumentor.instrument_app(app)

tracer = trace.get_tracer(SERVICE_NAME)


def simulate_db_lookup(item_id: int) -> dict:
    """Simulate a database lookup with variable latency and occasional slow queries."""
    is_slow = random.random() < SLOW_QUERY_PROBABILITY
    if is_slow:
        delay_s = random.uniform(SLOW_QUERY_MIN_MS, SLOW_QUERY_MAX_MS) / 1000.0
        query_type = "slow"
    else:
        delay_s = random.uniform(NORMAL_MIN_MS, NORMAL_MAX_MS) / 1000.0
        query_type = "normal"

    time.sleep(delay_s)
    return {
        "item_id": item_id,
        "stock": random.randint(0, 100),
        "query_type": query_type,
        "latency_ms": round(delay_s * 1000, 2),
    }


@app.get("/health")
async def health() -> dict:
    """Health check endpoint."""
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/inventory/{item_id}")
async def get_inventory(item_id: int) -> dict:
    """Look up inventory for an item with simulated DB latency."""
    with tracer.start_as_current_span("db-lookup") as span:
        span.set_attribute("db.system", "postgresql")
        span.set_attribute("db.operation", "SELECT")
        span.set_attribute("inventory.item_id", item_id)

        result = simulate_db_lookup(item_id)

        span.set_attribute("inventory.query_type", result["query_type"])
        span.set_attribute("inventory.latency_ms", result["latency_ms"])
        if result["query_type"] == "slow":
            span.set_attribute("inventory.slow_query", True)

    return result
