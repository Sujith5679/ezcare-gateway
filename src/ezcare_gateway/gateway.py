"""Request validation, guardrails, deadline, retries, and safe telemetry."""

import asyncio
import hashlib
import inspect
import json
import logging
import random
import re
from collections.abc import Awaitable, Callable, Mapping
from copy import deepcopy

from jsonschema.exceptions import ValidationError as SchemaValidationError
from pydantic import JsonValue, ValidationError
from referencing.exceptions import Unresolvable

from .config import GatewaySettings
from .errors import ConfigurationError, ErrorCode
from .models import (
    CONTRACT_VERSION,
    ErrorResponse,
    GatewayRequest,
    GatewayResponse,
    ModelInfo,
    SuccessResponse,
    Usage,
)
from .provider import Provider, ProviderCall, ProviderFailure, ProviderResult
from .schemas import output_validator

_LOG = logging.getLogger(__name__)
_VERSION_FORMAT = re.compile(r"[0-9]+\.[0-9]+")
_RETRYABLE_CODES = {
    ErrorCode.PROVIDER_TIMEOUT,
    ErrorCode.RATE_LIMITED,
    ErrorCode.PROVIDER_UNAVAILABLE,
}

RequestHook = Callable[[GatewayRequest], bool | Awaitable[bool]]
ResponseHook = Callable[[GatewayRequest, dict[str, JsonValue]], bool | Awaitable[bool]]


class Gateway:
    def __init__(
        self,
        settings: GatewaySettings,
        provider: Provider,
        *,
        request_hook: RequestHook | None = None,
        response_hook: ResponseHook | None = None,
    ) -> None:
        try:
            self._settings = GatewaySettings.model_validate(settings)
        except ValidationError:
            raise ConfigurationError() from None
        self._provider = provider
        self._request_hook = request_hook
        self._response_hook = response_hook

    async def run(self, raw: GatewayRequest | Mapping[str, object]) -> GatewayResponse:
        loop = asyncio.get_running_loop()
        started = loop.time()
        deadline = started + self._settings.timeout_ms / 1000
        raw_id = (
            raw.request_id
            if isinstance(raw, GatewayRequest)
            else (raw.get("request_id") if isinstance(raw, Mapping) else None)
        )
        request_id = raw_id if isinstance(raw_id, str) and raw_id else None
        try:
            async with asyncio.timeout_at(deadline):
                result = await self._run(raw, deadline)
                if loop.time() >= deadline:
                    raise TimeoutError
        except TimeoutError:
            result = ErrorResponse.from_code(request_id, ErrorCode.PROVIDER_TIMEOUT)
        except ProviderFailure as fault:
            result = ErrorResponse.from_code(request_id, fault.code)

        _LOG.info(
            "Gateway request completed",
            extra={
                "correlation_digest": (
                    hashlib.sha256(request_id.encode("utf-8", "surrogatepass")).hexdigest()
                    if request_id is not None
                    else None
                ),
                "latency_ms": round((loop.time() - started) * 1000, 2),
                "gateway_status": result.status,
                "gateway_error": result.error.code.value
                if isinstance(result, ErrorResponse)
                else None,
                "provider_name": self._settings.provider,
                "model_id": self._settings.model_id,
                "policy_version": self._settings.policy_version,
                "token_usage": result.usage.model_dump()
                if isinstance(result, SuccessResponse)
                else None,
            },
        )
        return result

    async def _run(
        self, raw: GatewayRequest | Mapping[str, object], deadline: float
    ) -> SuccessResponse:
        request = _validate_request(raw)
        validator = output_validator(request.output_schema)
        settings = self._settings
        if self._provider.name != settings.provider:
            raise ProviderFailure(ErrorCode.CONFIGURATION_ERROR)
        if (settings.require_request_hook and not callable(self._request_hook)) or (
            settings.require_response_hook and not callable(self._response_hook)
        ):
            raise ProviderFailure(ErrorCode.POLICY_ERROR)

        # Preparation is local input validation. Only the returned call can do I/O.
        try:
            call = self._provider.prepare(request, settings)
        except ProviderFailure:
            raise
        except Exception:
            raise ProviderFailure(ErrorCode.PROVIDER_ERROR) from None
        if self._request_hook is not None:
            await _run_hook(self._request_hook, request.model_copy(deep=True))

        candidate = await self._invoke(call, deadline)
        try:
            result = SuccessResponse(
                request_id=request.request_id,
                output=candidate.output,
                model=ModelInfo(
                    provider=settings.provider,
                    model_id=settings.model_id,
                    policy_version=settings.policy_version,
                ),
                usage=Usage(
                    input_tokens=candidate.input_tokens,
                    output_tokens=candidate.output_tokens,
                ),
            )
            json.dumps(result.output, allow_nan=False)
            validator.validate(result.output)
        except (
            ValidationError,
            SchemaValidationError,
            Unresolvable,
            ValueError,
            TypeError,
            AttributeError,
            RecursionError,
        ):
            raise ProviderFailure(ErrorCode.INVALID_OUTPUT) from None
        if self._response_hook is not None:
            await _run_hook(
                self._response_hook, request.model_copy(deep=True), deepcopy(result.output)
            )
        return result

    async def _invoke(self, call: ProviderCall, deadline: float) -> ProviderResult:
        loop = asyncio.get_running_loop()
        for attempt in range(self._settings.max_retries + 1):
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise TimeoutError
            try:
                return await call(remaining)
            except ProviderFailure as fault:
                if (
                    attempt == self._settings.max_retries
                    or not fault.transient
                    or fault.code not in _RETRYABLE_CODES
                    or fault.output_delivered
                ):
                    raise
                window = 0.25 * (2**attempt)
                delay = max(random.uniform(window / 2, window), fault.retry_after or 0)
                if delay >= deadline - loop.time():
                    raise
                await asyncio.sleep(delay)
            except TimeoutError:
                raise
            except Exception:
                raise ProviderFailure(ErrorCode.PROVIDER_ERROR) from None
        raise AssertionError("Provider attempt loop exhausted unexpectedly")


def _validate_request(raw: GatewayRequest | Mapping[str, object]) -> GatewayRequest:
    version = (
        raw.get("contract_version")
        if isinstance(raw, Mapping)
        else getattr(raw, "contract_version", None)
    )
    if (
        isinstance(version, str)
        and _VERSION_FORMAT.fullmatch(version)
        and version != CONTRACT_VERSION
    ):
        raise ProviderFailure(ErrorCode.UNSUPPORTED_VERSION)
    try:
        return GatewayRequest.model_validate(raw)
    except (ValidationError, RecursionError):
        raise ProviderFailure(ErrorCode.INVALID_REQUEST) from None


async def _run_hook(hook: Callable[..., bool | Awaitable[bool]], *args: object) -> None:
    try:
        decision = hook(*args)
        if inspect.isawaitable(decision):
            decision = await decision
    except Exception:
        raise ProviderFailure(ErrorCode.POLICY_ERROR) from None
    if decision is False:
        raise ProviderFailure(ErrorCode.POLICY_BLOCKED)
    if decision is not True:
        raise ProviderFailure(ErrorCode.POLICY_ERROR)
