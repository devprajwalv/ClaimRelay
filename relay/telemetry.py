import json
import logging
import os
from contextlib import contextmanager

from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

log = logging.getLogger("claimrelay")
tracer = trace.get_tracer("claimrelay")


def configure(service, role, app=None):
    name = f"claimrelay-{service}-{role}"
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    if endpoint:
        provider = TracerProvider(resource=Resource.create({"service.name": name}))
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        trace.set_tracer_provider(provider)
        if app:
            FastAPIInstrumentor.instrument_app(app, excluded_urls="health")
    return app


def carrier():
    headers = {}
    propagate.inject(headers)
    return headers


@contextmanager
def event_span(operation, service, event, kind, headers=None):
    context = propagate.extract(headers) if headers is not None else None
    fields = {"service": service, "claim_id": str(event.claim_id), "event_id": str(event.event_id),
              "correlation_id": str(event.correlation_id), "event_type": event.event_type}
    with tracer.start_as_current_span(operation, context=context, kind=kind, attributes=fields) as span:
        log.info(json.dumps({**fields, "operation": operation,
                             "trace_id": format(span.get_span_context().trace_id, "032x")}))
        yield span
