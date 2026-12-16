"""Adapted from sinoniks-assistant b879241: bounded provider, strict JSON and usage.
Source: backend/src/partner_agent/runtime/{provider,rag_provider}.py.
Only the transport loop is synchronous here because ALROSA uses sync SQLAlchemy.
"""
import json
import math
import zlib
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit
from typing import Any
import httpx
from .turn_stream import draft, publish, sink
from ..core.config import settings
from ..schemas.assistant import MigrationAnswer

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
RESPONSE_CHUNK_BYTES = 64 * 1024
RAG_RESPONSE_MAX_CHARS = 32000
CHAT_CLOUD_ENDPOINT = "https://polza.ai/api/v1"
RESPONSES_CLOUD_ENDPOINT = "https://api.voidluv.com/v1"

PublicProduct = Literal["autocad", "microsoft-excel", "photoshop", "visio"]
PUBLIC_PRODUCTS: dict[PublicProduct, str] = {
    "autocad": "AutoCAD",
    "microsoft-excel": "Microsoft Excel",
    "photoshop": "Adobe Photoshop",
    "visio": "Microsoft Visio",
}


@dataclass(frozen=True, slots=True)
class CloudBrief:
    task: Literal["plan", "compatibility", "risks", "software"]
    product: PublicProduct | None = None


def cloud_model_endpoint() -> str | None:
    endpoint = settings.assistant_endpoint.rstrip("/")
    if (settings.deployment_mode == "demo" and settings.assistant_cloud_public_enabled and settings.assistant_api_key
        and endpoint in {CHAT_CLOUD_ENDPOINT, RESPONSES_CLOUD_ENDPOINT}):
        return endpoint
    return None


def cloud_messages(brief: CloudBrief) -> list[dict[str, str]]:
    if brief.task == "software":
        product = PUBLIC_PRODUCTS.get(brief.product)
        if product is None:
            raise ProviderError("public_product_required")
        return [
            {"role": "system", "content": "Подскажи возможные аналоги публичного ПО и что проверить. "
             "Не заявляй подтверждённую совместимость, цены и лицензии. Ответь по-русски, "
             "только JSON с одним строковым полем message."},
            {"role": "user", "content": f"Подбери варианты для публичного продукта {product}."},
        ]
    task = {"plan": "предложи шаги миграции", "compatibility": "предложи проверки совместимости", "risks": "предложи проверку рисков"}[brief.task]
    return [{"role": "system", "content": "Дай общие рекомендации для перехода на отечественные ОС и офис. "
             "Не выдумывай названия, результаты проверок, сроки и числа. Ответь по-русски в JSON "
             'с полем "message" (строка) и необязательным полем "actions" (массив строк).'},
            {"role": "user", "content": f"Задача: {task}."}]


def local_model_endpoint() -> str | None:
    if not settings.assistant_local_model_enabled:
        return None
    try:
        endpoint = urlsplit(settings.assistant_endpoint)
        if (endpoint.scheme in {"http", "https"} and endpoint.hostname in {"127.0.0.1", "::1"}
            and not endpoint.username and endpoint.password is None and not endpoint.query and not endpoint.fragment
            and endpoint.port and endpoint.path.rstrip("/") == "/v1"):
            host = "[::1]" if endpoint.hostname == "::1" else "127.0.0.1"
            return f"{endpoint.scheme}://{host}:{endpoint.port}/v1"
    except ValueError:
        pass
    return None


def registry_model_endpoint() -> str | None:
    endpoint = settings.assistant_endpoint.rstrip("/")
    if settings.deployment_mode == "showcase":
        if (settings.assistant_cloud_public_enabled and settings.assistant_api_key
                and endpoint == RESPONSES_CLOUD_ENDPOINT and settings.assistant_model == "gpt-6.1-terra"):
            return endpoint
        return None
    cloud = cloud_model_endpoint()
    return cloud if cloud == RESPONSES_CLOUD_ENDPOINT else local_model_endpoint()


class ProviderError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)

def bounded_response_body(response: httpx.Response) -> bytes:
    """Bound both raw wire bytes and decompressed JSON, without eager HTTPX decoding."""
    length = response.headers.get("content-length")
    if length and length.isascii() and length.isdecimal() and int(length) > MAX_RESPONSE_BYTES:
        raise ProviderError("provider_response_too_large")
    encoding = response.headers.get("content-encoding", "identity").strip().lower()
    if encoding not in {"", "identity", "gzip", "deflate"}:
        raise ProviderError("provider_response_encoding")
    if response.is_stream_consumed:
        # Mock/custom transports may provide an already buffered, decoded response.
        # The production network path below reads raw bytes before allocating a full body.
        try:
            buffered = response.content
        except httpx.ResponseNotRead as exc:
            raise ProviderError("provider_request_failed") from exc
        if len(buffered) > MAX_RESPONSE_BYTES or response.num_bytes_downloaded > MAX_RESPONSE_BYTES:
            raise ProviderError("provider_response_too_large")
        return buffered
    decoder = (
        zlib.decompressobj(16 + zlib.MAX_WBITS if encoding == "gzip" else zlib.MAX_WBITS)
        if encoding in {"gzip", "deflate"} else None
    )
    body = bytearray()
    received = 0
    for chunk in response.iter_raw(chunk_size=RESPONSE_CHUNK_BYTES):
        received += len(chunk)
        if received > MAX_RESPONSE_BYTES:
            raise ProviderError("provider_response_too_large")
        # max_length prevents a small compressed chunk from allocating an unbounded result.
        decoded = (
            decoder.decompress(chunk, MAX_RESPONSE_BYTES - len(body) + 1) if decoder else chunk
        )
        if len(body) + len(decoded) > MAX_RESPONSE_BYTES:
            raise ProviderError("provider_response_too_large")
        body.extend(decoded)
    if decoder is not None and (not decoder.eof or decoder.unused_data):
        raise ProviderError("provider_request_failed")
    return bytes(body)

def normalize_usage(raw: Any) -> dict[str, int]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ProviderError("provider_invalid_usage")
    result: dict[str, int] = {}
    for target, aliases in (
        ("prompt_tokens", ("prompt_tokens", "input_tokens")),
        ("completion_tokens", ("completion_tokens", "output_tokens")),
        ("total_tokens", ("total_tokens",)),
    ):
        values = [raw[key] for key in aliases if key in raw]
        if any(type(value) is not int or value < 0 for value in values):
            raise ProviderError("provider_invalid_usage")
        if values:
            if len(set(values)) != 1:
                raise ProviderError("provider_invalid_usage")
            result[target] = values[0]
    return result

def decode_model_json(text: str) -> dict[str, Any]:
    """Reject ambiguous/unpersistable responses before validating their meaning."""
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate_key")
            result[key] = value
        return result

    def reject_constant(value: str) -> None:
        raise ValueError("nonfinite_number")

    # Accept a single complete JSON fence, never arbitrary prose or multiple objects.
    stripped = text.strip()
    if stripped.startswith("```json\n") and stripped.endswith("\n```"):
        text = stripped[8:-4]
    try:
        if len(text) > RAG_RESPONSE_MAX_CHARS:
            raise ValueError("response_size")
        decoded = json.loads(text, object_pairs_hook=unique, parse_constant=reject_constant)
        if not isinstance(decoded, dict):
            raise ValueError("object_required")
        pending: list[tuple[Any, int]] = [(decoded, 0)]
        nodes = 0
        while pending:
            value, depth = pending.pop()
            nodes += 1
            if depth > 64 or nodes > 50_000:
                raise ValueError("response_complexity")
            if isinstance(value, str):
                value.encode("utf-8", errors="strict")
                if "\x00" in value:
                    raise ValueError("nul_character")
            elif isinstance(value, float) and not math.isfinite(value):
                raise ValueError("nonfinite_number")
            elif isinstance(value, dict):
                pending.extend((item, depth + 1) for pair in value.items() for item in pair)
            elif isinstance(value, list):
                pending.extend((item, depth + 1) for item in value)
    except (ValueError, RecursionError, UnicodeError) as error:
        raise ProviderError("provider_invalid_rag_json") from error
    return decoded

def responses_text(payload: dict[str, Any]) -> str:
    if payload.get("status") != "completed" or not isinstance(payload.get("output"), list):
        raise ProviderError("provider_invalid_response")
    parts: list[str] = []
    for item in payload["output"]:
        if not isinstance(item, dict) or item.get("type") != "message" or item.get("role") != "assistant":
            continue
        for part in item.get("content", []):
            if (isinstance(part, dict) and part.get("type") == "output_text"
                    and isinstance(part.get("text"), str)):
                parts.append(part["text"])
    if not parts:
        raise ProviderError("provider_invalid_response")
    return "".join(parts)


def decode_registry_reply(text: str) -> dict:
    try:
        return decode_model_json(text)
    except ProviderError as error:
        cause = error.__cause__
        if not isinstance(cause, json.JSONDecodeError) or cause.msg != "Extra data":
            raise
        request = decode_model_json(text[:cause.pos])
        # Only the read is actionable here, even when a gateway appends a
        # premature answer or an incomplete second object to the same output.
        if set(request) == {"read_rows"}:
            return request
        if decode_model_json(text[cause.pos:]) != request:
            raise
        return request


def read_events(response: httpx.Response) -> dict:
    size = 0
    pending = b""
    text = previous = ""
    checkpoint = 0
    for chunk in response.iter_bytes():
        size += len(chunk)
        if size > MAX_RESPONSE_BYTES:
            raise ProviderError("provider_invalid_response")
        pending += chunk
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            if not line.startswith(b"data:"):
                continue
            event = json.loads(line[5:])
            if event.get("type") == "response.completed":
                return event["response"]
            if event.get("type") == "response.output_text.delta":
                text += event["delta"]
                if len(text) > RAG_RESPONSE_MAX_CHARS:
                    raise ProviderError("provider_invalid_response")
                if len(text) - checkpoint > 24:
                    checkpoint = len(text)
                    partial = draft(text)
                    if partial and partial != previous:
                        previous = partial
                        if not publish(draft=partial):
                            raise ProviderError("request_cancelled")
    raise ProviderError("provider_invalid_response")


def registry_functions(responses: bool) -> list[dict]:
    text = {"type":"string", "minLength":1, "maxLength":255}
    tools = []
    for name, description, fields, required in (
        ("plan_upgrades", "Максимальный прирост первой волны при заданном бюджете в рублях.",
         {"budget":{"type":"integer","minimum":0,"maximum":10**12},"department":text}, ["budget"]),
        ("software_impact", "Прогноз при подтверждении совместимости одной программы в отделе.",
         {"department":text,"software":text}, ["department","software"]),
    ):
        fn = {"name":name, "description":description, "strict":False,
              "parameters":{"type":"object","properties":fields,"required":required,"additionalProperties":False}}
        tools.append({"type":"function", **(fn if responses else {"function":fn})})
    return tools


def registry_call(payload: dict, responses: bool) -> dict | None:
    if responses:
        calls = [item for item in payload.get("output", []) if item.get("type") == "function_call"]
    else:
        calls = [item["function"] for item in payload["choices"][0]["message"].get("tool_calls") or []]
    if not calls:
        return None
    if len(calls) != 1 or calls[0].get("name") not in ("plan_upgrades", "software_impact"):
        raise ProviderError("provider_invalid_registry_reply")
    return {calls[0]["name"]: decode_model_json(calls[0]["arguments"])}


def complete_json(messages: list[dict[str, str]], endpoint: str | None, *, timeout: int,
                  registry_tools: bool | str = False) -> tuple[dict, dict[str, int]]:
    if endpoint is None:
        raise ProviderError("model_endpoint_forbidden")
    cloud = endpoint in {CHAT_CLOUD_ENDPOINT, RESPONSES_CLOUD_ENDPOINT}
    responses_api = endpoint == RESPONSES_CLOUD_ENDPOINT
    if responses_api:
        path = "/responses"
        payload = {"model": settings.assistant_model, "input": messages, "store": False,
                   "max_output_tokens": settings.assistant_max_output_tokens,
                   "text": {"format": {"type": "json_object"}}, "reasoning": {"effort": "low"}}
    else:
        path = "/chat/completions"
        payload = {"model": settings.assistant_model, "messages": messages,
                   "max_tokens": settings.assistant_max_output_tokens,
                   "response_format": {"type": "json_object"}, "reasoning": {"effort": "low"}}
        if cloud:
            payload["provider"] = {"only": ["openai"], "allow_fallbacks": False}
    if registry_tools == "calculations":
        payload.update(tools=registry_functions(responses_api), parallel_tool_calls=False)
    if responses_api and registry_tools and sink.get() is not None:
        payload["stream"] = True
    proxy = (settings.assistant_cloud_proxy or None) if cloud else None
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=min(10, timeout)),
                          follow_redirects=False, trust_env=False, proxy=proxy) as client:
            with client.stream("POST", endpoint + path,
                headers={"Authorization": "Bearer " + settings.assistant_api_key, "Accept-Encoding": "identity"},
                json=payload) as response:
                if response.status_code != 200:
                    code = {
                        400: "provider_request_rejected",
                        401: "provider_auth_failed",
                        402: "provider_budget_exceeded",
                        403: "provider_access_denied",
                        429: "provider_rate_limited",
                    }.get(response.status_code, "provider_unavailable")
                    raise ProviderError(code)
                if payload.get("stream") and "text/event-stream" in response.headers.get("content-type", ""):
                    payload = read_events(response)
                else:
                    payload = decode_model_json(bounded_response_body(response).decode("utf-8"))
        if registry_tools:
            call = registry_call(payload, responses_api)
            if call:
                return call, normalize_usage(payload.get("usage"))
        content = responses_text(payload) if responses_api else payload["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise ProviderError("provider_invalid_response")
        parsed = decode_registry_reply(content) if registry_tools else decode_model_json(content)
        return parsed, normalize_usage(payload.get("usage"))
    except ProviderError:
        raise
    except httpx.TimeoutException as exc:
        raise ProviderError("provider_request_timeout") from exc
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, UnicodeError) as exc:
        raise ProviderError("provider_invalid_response") from exc


def complete_migration(request: list[dict[str, str]] | CloudBrief) -> tuple[MigrationAnswer, dict[str, int]]:
    """One bounded request with the existing public or loopback policy."""
    cloud = isinstance(request, CloudBrief)
    endpoint = cloud_model_endpoint() if cloud else local_model_endpoint()
    messages = cloud_messages(request) if cloud else request
    content, usage = complete_json(messages, endpoint, timeout=90 if cloud else 60)
    try:
        return MigrationAnswer.model_validate(content), usage
    except ValueError as exc:
        raise ProviderError("provider_invalid_response") from exc
