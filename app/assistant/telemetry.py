"""Traces da aplicação, exportados por OTLP/HTTP para o Collector.

A aplicação decide o que capturar (config.CAPTURE_CONTENT). A redação de CPF e salário é do
Collector, a última barreira antes do backend.
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from . import config


def setup() -> None:
    resource = Resource.create({"service.name": config.OTEL_SERVICE_NAME,
                                "deployment.environment.name": config.APP_ENV})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=f"{config.OTEL_EXPORTER_OTLP_ENDPOINT}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=1000))
    trace.set_tracer_provider(provider)


tracer = trace.get_tracer("assistant")


@contextmanager
def stage(name: str, kind: trace.SpanKind = trace.SpanKind.INTERNAL, **attributes) -> Iterator[trace.Span]:
    """Um span por etapa. A mensagem de uma exceção pode citar conteúdo: ela segue a política de captura."""
    with tracer.start_as_current_span(name, kind=kind, attributes=attributes, record_exception=config.CAPTURE_CONTENT,
                                      set_status_on_exception=False) as span:
        try:
            yield span
        except Exception as exc:
            span.set_attribute("error.type", type(exc).__name__)
            span.set_status(trace.StatusCode.ERROR)
            raise


def capture(span: trace.Span, key: str, value: str) -> None:
    """Único caminho para pôr conteúdo (pergunta, mensagens, resposta) num span."""
    if config.CAPTURE_CONTENT:
        span.set_attribute(key, value)


def capture_messages(span: trace.Span, key: str, messages: list[dict]) -> None:
    """Mensagens no formato das GenAI semantic conventions, serializadas em JSON."""
    capture(span, key, json.dumps([{"role": m["role"], "parts": [{"type": "text", "content": m["content"]}]}
                                   for m in messages], ensure_ascii=False))
