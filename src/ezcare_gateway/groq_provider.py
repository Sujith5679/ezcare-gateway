"""Groq SDK adapter for non-streaming JSON object completions."""

import json
import logging
import math
import os
import ssl
from contextvars import ContextVar
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx
from groq import (
    APIConnectionError,
    APIError,
    APIResponseValidationError,
    APIStatusError,
    APITimeoutError,
    AsyncGroq,
    DefaultAsyncHttpxClient,
)
from pydantic import SecretStr

from .chat_wire import bounded_json, groq_reply, wire_messages, wire_tools
from .config import GatewaySettings
from .errors import ErrorCode
from .groq_payload import _assemble_messages, _parse_completion, structured_format
from .models import GatewayRequest
from .provider import ProviderCall, ProviderFailure, ProviderResult

_SDK_REQUEST = ContextVar("ezcare_groq_sdk_request", default=False)
_TEMPORARY_STATUS_CODES = {500, 502, 503, 504}


def _omit_sdk_diagnostics(record: logging.LogRecord) -> bool:
    return not _SDK_REQUEST.get()


class GroqProvider:
    name = "groq"

    def __init__(
        self, api_key: SecretStr | str | None, *, structured_outputs: bool = False, transport=None
    ) -> None:
        key = api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key
        self.structured_outputs = structured_outputs
        self._client = None
        if key and key.isascii() and key.isprintable() and not any(c.isspace() for c in key):
            # The SDK's debug records can include outbound messages and response details.
            for logger_name in (
                "groq._base_client",
                "groq._response",
                "httpcore.http11",
                "httpcore.http2",
            ):
                logging.getLogger(logger_name).addFilter(_omit_sdk_diagnostics)
            self._client = AsyncGroq(
                api_key=key,
                base_url="https://api.groq.com",
                max_retries=0,
                http_client=DefaultAsyncHttpxClient(
                    follow_redirects=False, trust_env=False,
                    **({"transport": transport} if transport is not None else {}),
                ),
            )

    @classmethod
    def from_env(cls) -> "GroqProvider":
        return cls(os.getenv("GROQ_API_KEY"))

    async def __aenter__(self) -> "GroqProvider":
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client is not None:
            await self._client.close()

    async def available_model_ids(self):
        """Read-only SDK metadata; callers own execution authorization and deadlines."""
        if self._client is None or self._client.is_closed():
            raise ProviderFailure(ErrorCode.CONFIGURATION_ERROR)
        scope = _SDK_REQUEST.set(True)
        try:
            result = await self._client.models.list()
            return {item.id for item in result.data}
        finally:
            _SDK_REQUEST.reset(scope)

    async def chat_model_ids(self) -> set[str]:
        try:
            return await self.available_model_ids()
        except APIStatusError as error:
            raise _status_failure(error) from None
        except APIError:
            raise ProviderFailure(ErrorCode.PROVIDER_UNAVAILABLE) from None

    async def complete_chat(self, request, model, output_tokens, timeout) -> ProviderResult:
        if self._client is None:
            raise ProviderFailure(ErrorCode.CONFIGURATION_ERROR)
        payload = {
            "model": model.model_id,
            "messages": wire_messages(request),
            "max_completion_tokens": output_tokens,
            "stream": False,
        }
        if model.model_id.startswith("openai/gpt-oss-"):
            payload["reasoning_effort"] = "low"
        if request.tools:
            payload.update(tools=wire_tools(request), tool_choice="auto", parallel_tool_calls=False)
        if request.response_schema is not None:
            payload["response_format"] = {"type": "json_object"}
        scope = _SDK_REQUEST.set(True)
        try:
            async with self._client.chat.completions.with_streaming_response.create(
                **payload, timeout=timeout
            ) as response:
                return groq_reply(await bounded_json(response.http_response), model.model_id)
        except (APITimeoutError, httpx.TimeoutException):
            raise ProviderFailure(ErrorCode.PROVIDER_TIMEOUT, transient=True) from None
        except APIStatusError as error:
            raise _status_failure(error) from None
        except APIConnectionError as error:
            raise ProviderFailure(
                ErrorCode.PROVIDER_UNAVAILABLE, transient=_is_transient_connection(error)
            ) from None
        except httpx.TransportError:
            raise ProviderFailure(ErrorCode.PROVIDER_UNAVAILABLE, transient=True) from None
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
            raise ProviderFailure(ErrorCode.INVALID_OUTPUT) from None
        except APIError:
            raise ProviderFailure(ErrorCode.PROVIDER_ERROR) from None
        finally:
            _SDK_REQUEST.reset(scope)

    def prepare(self, request: GatewayRequest, settings: GatewaySettings) -> ProviderCall:
        client = self._client
        if client is None or client.is_closed():
            raise ProviderFailure(ErrorCode.CONFIGURATION_ERROR)
        try:
            messages = _assemble_messages(request)
            # Estimate the input budget from serialized bytes and framing headroom.
            message_bytes = len(json.dumps(messages, ensure_ascii=True).encode("utf-8"))
        except (ValueError, TypeError, RecursionError):
            raise ProviderFailure(ErrorCode.INVALID_REQUEST) from None
        if message_bytes + 64 + 32 * len(messages) > settings.max_input_tokens:
            raise ProviderFailure(ErrorCode.INVALID_REQUEST)

        async def invoke(remaining_seconds: float) -> ProviderResult:
            scope = _SDK_REQUEST.set(True)
            try:
                response = await client.chat.completions.create(
                    model=settings.model_id,
                    messages=messages,
                    response_format=structured_format(request)
                    if self.structured_outputs
                    else {"type": "json_object"},
                    max_completion_tokens=settings.max_output_tokens,
                    tool_choice="none",
                    stream=False,
                    timeout=remaining_seconds,
                    **(
                        {"include_reasoning": False, "reasoning_effort": "low"}
                        if settings.model_id in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}
                        else {}
                    ),
                )
                if self.structured_outputs and response.model != settings.model_id:
                    raise ProviderFailure(ErrorCode.INVALID_OUTPUT)
                return _parse_completion(response)
            except APITimeoutError:
                raise ProviderFailure(ErrorCode.PROVIDER_TIMEOUT, transient=True) from None
            except APIConnectionError as error:
                raise ProviderFailure(
                    ErrorCode.PROVIDER_UNAVAILABLE, transient=_is_transient_connection(error)
                ) from None
            except APIStatusError as error:
                raise _status_failure(error) from None
            except (
                APIResponseValidationError,
                ValueError,
                TypeError,
                AttributeError,
                RecursionError,
            ):
                raise ProviderFailure(ErrorCode.INVALID_OUTPUT) from None
            except APIError:
                raise ProviderFailure(ErrorCode.PROVIDER_ERROR) from None
            finally:
                _SDK_REQUEST.reset(scope)

        return invoke


def _is_transient_connection(error: APIConnectionError) -> bool:
    cause = error.__cause__
    if not isinstance(cause, (httpx.NetworkError, httpx.RemoteProtocolError)):
        return False
    while cause is not None:
        if isinstance(cause, ssl.SSLError):
            return False
        cause = cause.__cause__
    return True


def _status_failure(error: APIStatusError) -> ProviderFailure:
    status = error.status_code
    if status in (401, 403):
        return ProviderFailure(ErrorCode.CONFIGURATION_ERROR)
    body = error.body
    details = body.get("error", body) if isinstance(body, dict) else None
    code = details.get("code") if isinstance(details, dict) else None
    if code == "json_validate_failed":
        return ProviderFailure(ErrorCode.INVALID_OUTPUT)
    if code in ("insufficient_quota", "billing_hard_limit_reached"):
        return ProviderFailure(ErrorCode.RATE_LIMITED)
    retry_after = _retry_after_seconds(error.response.headers.get("Retry-After"))
    if status == 408:
        return ProviderFailure(ErrorCode.PROVIDER_TIMEOUT, transient=True, retry_after=retry_after)
    if status == 429:
        return ProviderFailure(ErrorCode.RATE_LIMITED, transient=True, retry_after=retry_after)
    if 500 <= status < 600:
        return ProviderFailure(
            ErrorCode.PROVIDER_UNAVAILABLE,
            transient=status in _TEMPORARY_STATUS_CODES,
            retry_after=retry_after,
        )
    failure = ProviderFailure(ErrorCode.PROVIDER_ERROR)
    message = details.get("message", "") if isinstance(details, dict) else ""
    keywords = (
        "$ref",
        "$defs",
        "anyOf",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "maxItems",
        "minItems",
        "uniqueItems",
        "schema",
        "required",
        "additionalProperties",
        "recurs",
        "nullable",
    )
    failure.schema_keywords = tuple(
        k for k in keywords if isinstance(message, str) and k.casefold() in message.casefold()
    )
    failure.http_status = status
    return failure


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                date = date.replace(tzinfo=UTC)
            seconds = max(0.0, (date - datetime.now(UTC)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None
