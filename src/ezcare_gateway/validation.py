"""Request validation, guardrails, deadline, retries, and safe telemetry."""

import inspect
import json
import re
from collections.abc import Awaitable, Callable, Mapping

from jsonschema.exceptions import ValidationError as SchemaValidationError
from pydantic import ValidationError
from referencing.exceptions import Unresolvable

from .errors import ErrorCode
from .models import (
    CONTRACT_VERSION,
    GatewayRequest,
    ModelInfo,
    SuccessResponse,
    Usage,
)
from .provider import ProviderFailure

_VERSION_FORMAT = re.compile(r"[0-9]+\.[0-9]+")


def validate_output(request, settings, candidate, validator):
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
    return result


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
