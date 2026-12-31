"""Bounded native Ollama chat on a loopback server through contract 0.1."""

import json
import re

import httpx

from .chat_wire import bounded_json, ollama_reply, wire_messages, wire_tools
from .config import GatewaySettings
from .errors import ConfigurationError, ErrorCode
from .groq_payload import _assemble_messages
from .models import GatewayRequest
from .provider import ProviderCall, ProviderFailure, ProviderResult

_HOSTS = {"127.0.0.1", "::1"}
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*(?::[A-Za-z0-9_.-]+)?\Z")
_MAX_WIRE_BYTES = 262_144


class OllamaProvider:
    name = "ollama"

    def __init__(
        self, origin="http://127.0.0.1:11434", *, context_size=2048, transport=None, keep_alive=0
    ) -> None:
        try:
            url = httpx.URL(origin)
        except (TypeError, ValueError, httpx.InvalidURL):
            raise ConfigurationError() from None
        if (
            url.scheme != "http"
            or url.host not in _HOSTS
            or url.username
            or url.password
            or url.path != "/"
            or url.query
            or url.fragment
            or type(context_size) is not int
            or not 1024 <= context_size <= 8192
        ):
            raise ConfigurationError()
        self.context_size = context_size
        self.keep_alive = keep_alive
        self._client = httpx.AsyncClient(
            base_url=url,
            transport=transport,
            follow_redirects=False,
            trust_env=False,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.close()

    async def chat_model_ids(self) -> set[str]:
        try:
            async with self._client.stream("GET", "/api/tags") as response:
                response.raise_for_status()
                rows = (await bounded_json(response))["models"]
                return {row["name"] for row in rows if isinstance(row.get("name"), str)}
        except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError):
            raise ProviderFailure(ErrorCode.PROVIDER_UNAVAILABLE) from None

    async def complete_chat(self, request, model, output_tokens, timeout) -> ProviderResult:
        if not _MODEL.fullmatch(model.model_id) or "cloud" in model.model_id.casefold():
            raise ProviderFailure(ErrorCode.CONFIGURATION_ERROR)
        messages, names = [], {}
        for wire in wire_messages(request):
            row = {key: value for key, value in wire.items() if key not in {"tool_call_id", "tool_calls"}}
            if "tool_calls" in wire:
                row["tool_calls"] = []
                for call in wire["tool_calls"]:
                    function = call["function"]
                    names[call["id"]] = function["name"]
                    row["tool_calls"].append({
                        "function": {"name": function["name"], "arguments": json.loads(function["arguments"])}
                    })
            if wire["role"] == "tool":
                row["tool_name"] = names[wire["tool_call_id"]]
            messages.append(row)
        payload = {
            "model": model.model_id, "messages": messages, "stream": True,
            "keep_alive": self.keep_alive,
            "options": {"num_ctx": model.context_size, "num_predict": output_tokens},
        }
        if model.cpu_only:
            payload["options"]["num_gpu"] = 0
            payload["think"] = False
        if request.tools:
            payload["tools"] = wire_tools(request)
        if request.response_schema is not None:
            payload["format"] = request.response_schema
        try:
            async with self._client.stream(
                "POST", "/api/chat", json=payload, timeout=timeout,
                headers={"Accept-Encoding": "identity"},
            ) as response:
                status = response.status_code
                if status == 429:
                    raise ProviderFailure(ErrorCode.RATE_LIMITED, transient=True)
                if status in {401, 403, 404}:
                    raise ProviderFailure(ErrorCode.CONFIGURATION_ERROR)
                if status >= 500:
                    raise ProviderFailure(ErrorCode.PROVIDER_UNAVAILABLE, transient=True)
                if status != 200:
                    raise ProviderFailure(ErrorCode.PROVIDER_ERROR)
                return await ollama_reply(response, model.model_id)
        except httpx.TimeoutException:
            raise ProviderFailure(ErrorCode.PROVIDER_TIMEOUT, transient=True) from None
        except httpx.TransportError:
            raise ProviderFailure(ErrorCode.PROVIDER_UNAVAILABLE, transient=True) from None
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
            raise ProviderFailure(ErrorCode.INVALID_OUTPUT) from None

    def prepare(self, request: GatewayRequest, settings: GatewaySettings) -> ProviderCall:
        model = settings.model_id
        if self._client.is_closed or not _MODEL.fullmatch(model) or "cloud" in model.casefold():
            raise ProviderFailure(ErrorCode.CONFIGURATION_ERROR)
        messages = _assemble_messages(request)
        estimate = len(json.dumps(messages).encode()) + 64 + 32 * len(messages)
        if (
            estimate > settings.max_input_tokens
            or estimate + settings.max_output_tokens > self.context_size
        ):
            raise ProviderFailure(ErrorCode.INVALID_REQUEST)
        payload = {
            "model": model,
            "messages": messages,
            "format": request.output_schema,
            "stream": True,
            "think": False,
            "keep_alive": "2m",
            "options": {
                "num_ctx": self.context_size,
                "num_gpu": 0,
                "num_predict": settings.max_output_tokens,
                "temperature": 0,
            },
        }

        async def invoke(remaining: float) -> ProviderResult:
            try:
                async with self._client.stream(
                    "POST",
                    "/api/chat",
                    json=payload,
                    timeout=remaining,
                    headers={"Accept-Encoding": "identity"},
                ) as response:
                    if response.status_code == 429:
                        raise ProviderFailure(ErrorCode.RATE_LIMITED)
                    if response.status_code in {401, 403, 404}:
                        raise ProviderFailure(ErrorCode.CONFIGURATION_ERROR)
                    if response.status_code >= 500:
                        raise ProviderFailure(ErrorCode.PROVIDER_UNAVAILABLE)
                    if response.status_code != 200:
                        raise ProviderFailure(ErrorCode.PROVIDER_ERROR)
                    return await _read_chat(response, model)
            except httpx.TimeoutException:
                raise ProviderFailure(ErrorCode.PROVIDER_TIMEOUT, transient=True) from None
            except httpx.TransportError:
                raise ProviderFailure(ErrorCode.PROVIDER_UNAVAILABLE, transient=True) from None
            except (ValueError, TypeError, RecursionError):
                raise ProviderFailure(ErrorCode.INVALID_OUTPUT) from None

        return invoke


async def _read_chat(response: httpx.Response, model: str) -> ProviderResult:
    pending = bytearray()
    content = []
    total = 0
    final = None
    expected = model if ":" in model else model + ":latest"
    async for chunk in response.aiter_bytes(chunk_size=4096):
        total += len(chunk)
        if total > _MAX_WIRE_BYTES:
            raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
        pending.extend(chunk)
        while (boundary := pending.find(b"\n")) >= 0:
            line = bytes(pending[:boundary]).strip()
            del pending[: boundary + 1]
            if not line:
                continue
            packet = json.loads(line)
            if (
                final is not None
                or not isinstance(packet, dict)
                or packet.get("model") not in {model, expected}
                or packet.get("error")
                or packet.get("remote_model")
                or packet.get("remote_host")
                or type(packet.get("done")) is not bool
            ):
                raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
            message = packet.get("message")
            if (
                not isinstance(message, dict)
                or message.get("role") != "assistant"
                or not isinstance(message.get("content"), str)
                or message.get("tool_calls")
                or message.get("images")
                or message.get("thinking")
            ):
                raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
            content.append(message["content"])
            if packet["done"]:
                final = packet
    if pending.strip() or final is None or final.get("done_reason") != "stop":
        raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
    usage = (final.get("prompt_eval_count"), final.get("eval_count"))
    if any(count is not None and (type(count) is not int or count < 0) for count in usage):
        raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
    return ProviderResult(json.loads("".join(content)), *usage)
