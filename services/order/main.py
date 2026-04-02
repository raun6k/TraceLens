import os
import logging

import httpx
from fastapi import FastAPI, HTTPException
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

OTEL_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4317")
INVENTORY_SERVICE_URL = os.getenv("INVENTORY_SERVICE_URL", "http://inventory:8002")
SERVICE_NAME = "order"


def setup_tracing() -> None:
    """Configure OpenTelemetry tracing with OTLP gRPC exporter."""
    resource = Resource.create({"service.name": SERVICE_NAME})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=OTEL_ENDPOINT, insecure=True)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)


setup_tracing()

app = FastAPI(title="Order Service", version="1.0.0")
FastAPIInstrumentor.instrument_app(app)
HTTPXClientInstrumentor().instrument()

tracer = trace.get_tracer(SERVICE_NAME)


@app.get("/health")
async def health() -> dict:
    """Health check endpoint."""
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/order/{order_id}")
async def get_order(order_id: int) -> dict:
    """Process order logic and check inventory."""
    with tracer.start_as_current_span("process-order-logic") as span:
        span.set_attribute("order.id", order_id)
        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(
                    f"{INVENTORY_SERVICE_URL}/inventory/{order_id}",
                    timeout=10.0,
                )
                response.raise_for_status()
                inventory_data = response.json()
            except httpx.HTTPStatusError as exc:
                raise HTTPException(status_code=exc.response.status_code, detail=str(exc))
            except httpx.RequestError as exc:
                raise HTTPException(status_code=503, detail=f"Inventory service unavailable: {exc}")

        return {
            "order_id": order_id,
            "status": "processed",
            "inventory": inventory_data,
        }
