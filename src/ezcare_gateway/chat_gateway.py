"""Task routing, safe chat completion, operational limits and availability."""

import asyncio
import json
import logging
import time
from collections import Counter, deque
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

from pydantic import ValidationError

from .chat_contract import (
    ChatLimits,
    ChatMessage,
    ChatModel,
    ChatReply,
    ChatRequest,
    Progress,
    TaskRoute,
)
from .errors import ConfigurationError, ErrorCode
from .gateway import _RETRYABLE_CODES, _run_hook, invoke_with_retry
from .models import Usage
from .provider import ProviderFailure, ProviderResult
from .schemas import output_validator

_LOG = logging.getLogger(__name__)
_FALLBACK = {*_RETRYABLE_CODES, ErrorCode.CONFIGURATION_ERROR}


class ChatAdapter(Protocol):
    async def complete_chat(
        self, request: ChatRequest, model: ChatModel, output_tokens: int, timeout: float
    ) -> ProviderResult: ...

    async def chat_model_ids(self) -> set[str]: ...


@dataclass
class Circuit:
    failures: int = 0
    until: float = 0
    probing: bool = False


def _reject(code=ErrorCode.INVALID_REQUEST):
    raise ProviderFailure(code)


def _wire_json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _budget(request, model, output):
    # Approximate text tokens, with headroom for framing. Images have a separate wire cap.
    framing = [message.model_dump(exclude={"images"}, exclude_defaults=True) for message in request.messages]
    schema = [tool.model_dump() for tool in request.tools]
    wire = len(_wire_json([framing, schema, request.response_schema]).encode())
    estimate = (wire + 2) // 3 + 24 * len(framing)
    if estimate > model.max_input_tokens or (
        model.provider == "ollama" and estimate + output > model.context_size
    ):
        _reject()


def _prepare(request):
    definitions = {tool.function.name: output_validator(tool.function.parameters) for tool in request.tools}
    if len(definitions) != len(request.tools) or (request.tools and request.response_schema is not None):
        _reject()
    pending = set()
    seen = set()
    for message in request.messages:
        if message.role == "tool":
            if message.tool_call_id not in pending:
                _reject()
            pending.remove(message.tool_call_id)
        else:
            if pending:
                _reject()
            for call in message.tool_calls:
                if call.id in seen:
                    _reject()
                seen.add(call.id)
                pending.add(call.id)
    if pending:
        _reject()
    return definitions, output_validator(request.response_schema) if request.response_schema is not None else None


def _validated(candidate, cap, tools, response_schema, prior_ids):
    try:
        message = ChatMessage.model_validate(candidate.output)
        if (
            message.role != "assistant" or message.images or len(message.content) > 6000
            or not (message.content.strip() or message.tool_calls)
            or (candidate.output_tokens is not None and candidate.output_tokens > cap)
        ):
            _reject(ErrorCode.INVALID_OUTPUT)
        for call in message.tool_calls:
            if call.id in prior_ids or call.function.name not in tools:
                _reject(ErrorCode.INVALID_OUTPUT)
            prior_ids.add(call.id)
            arguments = json.loads(call.function.arguments)
            _wire_json(arguments)
            if not isinstance(arguments, dict) or not tools[call.function.name].is_valid(arguments):
                _reject(ErrorCode.INVALID_OUTPUT)
        if response_schema is not None:
            value = json.loads(message.content)
            _wire_json(value)
            if not isinstance(value, dict) or not response_schema.is_valid(value):
                _reject(ErrorCode.INVALID_OUTPUT)
        usage = Usage(input_tokens=candidate.input_tokens, output_tokens=candidate.output_tokens)
    except (ValidationError, TypeError, ValueError, RecursionError):
        raise ProviderFailure(ErrorCode.INVALID_OUTPUT) from None
    return message, usage


class ChatGateway:
    def __init__(
        self,
        models: Mapping[str, ChatModel],
        routes: Mapping[str, TaskRoute],
        providers: Mapping[str, Callable[[], AbstractAsyncContextManager[ChatAdapter]]],
        *,
        limits: ChatLimits | None = None,
        request_hook=None,
        response_hook=None,
    ):
        self.models = {key: model.model_copy(deep=True) for key, model in models.items()}
        self.routes = {key: route.model_copy(deep=True) for key, route in routes.items()}
        self.providers = dict(providers)
        if any(
            key not in self.models or self.models[key].provider not in self.providers
            or (route.private_only and self.models[key].provider != "ollama")
            for route in self.routes.values() for key in route.models
        ):
            raise ConfigurationError()
        self.limits = limits or ChatLimits()
        self.request_hook = request_hook
        self.response_hook = response_hook
        self._lock = Lock()
        self._rate: dict[tuple[str, str], deque] = {}
        self._active: Counter = Counter()
        self._circuit = {provider: Circuit() for provider in self.providers}
        self._observed: Counter = Counter()
        self._next_prune = 0

    def _charge(self, bucket, limit):
        now = time.monotonic()
        with self._lock:
            if now >= self._next_prune:
                self._rate = {key: times for key, times in self._rate.items() if times[-1] > now - 60}
                self._next_prune = now + 60
            times = self._rate.setdefault(bucket, deque())
            while times and times[0] <= now - 60:
                times.popleft()
            if len(times) >= limit or len(self._rate) > 4096:
                if not times:
                    self._rate.pop(bucket, None)
                _reject(ErrorCode.RATE_LIMITED)
            times.append(now)

    def _enter(self, name):
        with self._lock:
            circuit = self._circuit[name]
            if circuit.until > time.monotonic() or circuit.probing:
                _reject(ErrorCode.PROVIDER_UNAVAILABLE)
            if self._active.total() >= self.limits.global_concurrency or (
                self._active[name] >= self.limits.provider_concurrency
            ):
                _reject(ErrorCode.RATE_LIMITED)
            circuit.probing = bool(circuit.until)
            self._active[name] += 1

    def _leave(self, name, outcome):
        with self._lock:
            self._active[name] -= 1
            circuit = self._circuit[name]
            circuit.probing = False
            if outcome in _RETRYABLE_CODES:
                circuit.failures += 1
                if circuit.failures >= self.limits.circuit_failures:
                    circuit.until = time.monotonic() + self.limits.circuit_seconds
            elif outcome == "ok":
                self._circuit[name] = Circuit()

    def snapshot(self):
        with self._lock:
            return {
                name: {
                    "active": self._active[name],
                    "circuit_open": circuit.until > time.monotonic(),
                    "completed": self._observed[name, "ok"],
                    "failed": self._observed[name, "failed"],
                }
                for name, circuit in self._circuit.items()
            }

    async def health(self, name, timeout=3):
        if name not in self.providers:
            _reject(ErrorCode.CONFIGURATION_ERROR)
        try:
            self._charge(("provider", name), self.limits.per_provider_minute)
            async with asyncio.timeout(timeout), self.providers[name]() as adapter:
                ids = await adapter.chat_model_ids()
        except (ProviderFailure, TimeoutError):
            return {"available": False, "models": []}
        return {
            "available": True,
            "models": sorted({model.model_id for model in self.models.values()
                              if model.provider == name and model.model_id in ids}),
        }

    async def invoke(self, request: ChatRequest, progress: Progress | None = None, *, authorize=None) -> ChatReply:
        try:
            request = ChatRequest.model_validate(request)
        except ValidationError:
            raise ProviderFailure(ErrorCode.INVALID_REQUEST) from None
        route = self.routes.get(request.task)
        if not route:
            _reject(ErrorCode.CONFIGURATION_ERROR)
        if route.private_only and request.privacy != "private":
            _reject(ErrorCode.POLICY_BLOCKED)
        deadline = asyncio.get_running_loop().time() + route.timeout_seconds
        try:
            async with asyncio.timeout_at(deadline):
                return await self._route(request, route, deadline, progress, authorize)
        except TimeoutError:
            raise ProviderFailure(ErrorCode.PROVIDER_TIMEOUT) from None

    async def _route(self, request, route, deadline, progress, authorize):
        if self.request_hook:
            await _run_hook(self.request_hook, request.model_copy(deep=True))
        self._charge(("actor", request.actor), self.limits.per_actor_minute)
        tools, schema = _prepare(request)
        capabilities = {"text"}
        if tools:
            capabilities.add("tools")
        if schema is not None:
            capabilities.add("schema")
        if any(message.images for message in request.messages):
            if request.privacy == "public":
                _reject(ErrorCode.POLICY_BLOCKED)
            capabilities.add("vision")
        available = [self.models[key] for key in route.models if (
            (request.privacy == "public" or self.models[key].provider == "ollama")
            and capabilities.issubset(self.models[key].capabilities)
        )]
        if not available:
            _reject(ErrorCode.POLICY_BLOCKED)
        for index, model in enumerate(available):
            try:
                return await self._complete(request, model, route, tools, schema, deadline, progress, authorize)
            except ProviderFailure as fault:
                if (
                    index == len(available) - 1 or fault.code not in _FALLBACK
                    or fault.output_delivered or available[index + 1].provider != "ollama"
                ):
                    raise
        raise AssertionError("Chat route exhausted unexpectedly")

    async def _complete(self, request, model, route, tools, schema, deadline, progress, authorize):
        name = model.provider
        cap = min(request.max_output_tokens or model.max_output_tokens, model.max_output_tokens)
        _budget(request, model, cap)
        self._enter(name)
        started = time.monotonic()
        outcome = "cancelled"
        usage = None
        try:
            async with self.providers[name]() as adapter:
                async def attempt(remaining):
                    if name == "groq" and authorize is not None:
                        await _run_hook(authorize)
                    self._charge(("provider", name), self.limits.per_provider_minute)
                    if progress:
                        progress("online_model" if name == "groq" else "local_model")
                    return await adapter.complete_chat(request, model, cap, remaining)

                candidate = await invoke_with_retry(attempt, deadline, route.max_retries)
            if name == "groq" and authorize is not None:
                await _run_hook(authorize)
            prior_ids = {call.id for message in request.messages for call in message.tool_calls}
            message, usage = _validated(candidate, cap, tools, schema, prior_ids)
            if self.response_hook:
                await _run_hook(self.response_hook, request.model_copy(deep=True), message.model_copy(deep=True))
            outcome = "ok"
            return ChatReply(message, name, model.model_id, usage)
        except ProviderFailure as fault:
            outcome = fault.code
            raise
        except asyncio.CancelledError:
            if asyncio.get_running_loop().time() >= deadline:
                outcome = ErrorCode.PROVIDER_TIMEOUT
            raise
        finally:
            self._leave(name, outcome)
            with self._lock:
                self._observed[name, "ok" if outcome == "ok" else "failed"] += 1
            _LOG.info("Gateway chat completed", extra={
                "gateway_status": outcome,
                "provider_name": name,
                "model_id": model.model_id,
                "latency_ms": round((time.monotonic() - started) * 1000, 2),
                "token_usage": usage.model_dump() if usage else None,
            })

    async def stream(self, request: ChatRequest, *, authorize=None) -> AsyncIterator[str | ChatReply]:
        """Stream activity only until a complete response passes local validation."""
        events: asyncio.Queue = asyncio.Queue(maxsize=8)

        def activity(stage):
            if not events.full():
                events.put_nowait(stage)

        async def run():
            try:
                await events.put(await self.invoke(request, activity, authorize=authorize))
            except ProviderFailure as fault:
                await events.put(fault)
            except Exception:
                await events.put(ProviderFailure(ErrorCode.PROVIDER_ERROR))

        work = asyncio.create_task(run())
        try:
            while True:
                item = await events.get()
                if isinstance(item, ProviderFailure):
                    raise item
                yield item
                if isinstance(item, ChatReply):
                    return
        finally:
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)
