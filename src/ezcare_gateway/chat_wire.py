"""Bound provider packets before exposing an assistant proposal."""

import json
from uuid import uuid4

from .errors import ErrorCode
from .provider import ProviderFailure, ProviderResult

MAX_WIRE = 500_000


async def bounded_json(response):
    buffer = bytearray()
    async for chunk in response.aiter_bytes():
        buffer.extend(chunk)
        if len(buffer) > MAX_WIRE:
            raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
    return json.loads(buffer)


def wire_messages(request):
    messages = []
    for row in request.messages:
        wire = row.model_dump(exclude_defaults=True)
        if row.tool_calls:
            wire["tool_calls"] = [call.model_dump() for call in row.tool_calls]
        messages.append(wire)
    return messages


def wire_tools(request):
    return [row.model_dump() for row in request.tools]


def groq_reply(packet, model):
    if packet.get("model", model) != model or len(packet["choices"]) != 1:
        raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
    choice = packet["choices"][0]
    message = choice["message"]
    if (
        choice["finish_reason"] not in {"stop", "tool_calls"}
        or message.get("executed_tools") or message.get("refusal")
        or bool(message.get("tool_calls")) != (choice["finish_reason"] == "tool_calls")
        or message.get("role", "assistant") != "assistant"
    ):
        raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
    output = {"role": "assistant", "content": message.get("content") or ""}
    if message.get("tool_calls"):
        output["tool_calls"] = message["tool_calls"]
    usage = packet.get("usage") or {}
    return ProviderResult(output, usage.get("prompt_tokens"), usage.get("completion_tokens"))


async def ollama_reply(response, model):
    buffer = bytearray()
    parts = []
    calls = []
    size = 0
    terminal = None

    def record(raw):
        nonlocal terminal
        packet = json.loads(raw)
        if (
            terminal is not None or packet.get("error") or packet.get("remote_model")
            or packet.get("remote_host") or type(packet.get("done")) is not bool
            or packet.get("model", model) not in {model, model + ":latest"}
        ):
            raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
        message = packet["message"]
        if message.get("role", "assistant") != "assistant" or message.get("images"):
            raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
        content = message.get("content", "")
        if not isinstance(content, str):
            raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
        parts.append(content)
        for call in message.get("tool_calls") or []:
            function = call["function"]
            calls.append({
                "id": uuid4().hex, "type": "function",
                "function": {
                    "name": function["name"],
                    "arguments": json.dumps(function["arguments"], allow_nan=False),
                },
            })
            if len(calls) > 4:
                raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
        if packet["done"]:
            terminal = packet

    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > MAX_WIRE:
            raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
        buffer.extend(chunk)
        while (boundary := buffer.find(b"\n")) >= 0:
            line = bytes(buffer[:boundary]).strip()
            del buffer[: boundary + 1]
            if line:
                record(line)
    if buffer.strip():
        record(buffer)
    if terminal is None or terminal.get("done_reason", "stop") not in {"stop", "tool_calls"}:
        raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
    result = {"role": "assistant", "content": "".join(parts)}
    if calls:
        result["tool_calls"] = calls
    return ProviderResult(result, terminal.get("prompt_eval_count"), terminal.get("eval_count"))
