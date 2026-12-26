"""O único componente que fala com o provider."""

import httpx
from opentelemetry.trace import SpanKind

from . import config, telemetry

_client = httpx.Client(
    base_url=config.PROVIDER_BASE_URL,
    headers={"Authorization": f"Bearer {config.PROVIDER_API_KEY}"},
    timeout=20.0,
)


def _span(operation: str, model: str):
    return telemetry.stage(f"{operation} {model}", kind=SpanKind.CLIENT, **{
        "gen_ai.operation.name": operation, "gen_ai.provider.name": "openai", "gen_ai.request.model": model})


def chat(messages: list[dict]) -> str:
    """Devolve o texto gerado. O uso de tokens fica no span."""
    with _span("chat", config.CHAT_MODEL) as span:
        telemetry.capture_messages(span, "gen_ai.input.messages", messages)
        response = _client.post("/chat/completions", json={"model": config.CHAT_MODEL, "messages": messages})
        response.raise_for_status()
        body = response.json()
        usage = body.get("usage", {})
        span.set_attribute("gen_ai.usage.input_tokens", usage.get("prompt_tokens", 0))
        span.set_attribute("gen_ai.usage.output_tokens", usage.get("completion_tokens", 0))
        span.set_attribute("gen_ai.usage.cache_read.input_tokens",
                           usage.get("prompt_tokens_details", {}).get("cached_tokens", 0))
        text = body["choices"][0]["message"]["content"]
        telemetry.capture_messages(span, "gen_ai.output.messages", [{"role": "assistant", "content": text}])
        return text


def embed(texts: list[str]) -> list[list[float]]:
    with _span("embeddings", config.EMBEDDING_MODEL) as span:
        response = _client.post("/embeddings", json={"model": config.EMBEDDING_MODEL, "input": texts})
        response.raise_for_status()
        body = response.json()
        span.set_attribute("gen_ai.usage.input_tokens", body.get("usage", {}).get("prompt_tokens", 0))
        data = sorted(body["data"], key=lambda item: item["index"])
        return [item["embedding"] for item in data]
