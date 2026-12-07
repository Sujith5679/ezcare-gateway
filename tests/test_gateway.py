import asyncio
import logging
import time

import pytest
from pydantic import TypeAdapter

import ezcare_gateway.gateway as lifecycle
from ezcare_gateway import (
    ConfigurationError,
    ErrorCode,
    ErrorResponse,
    Gateway,
    GatewayRequest,
    GatewayResponse,
    GatewaySettings,
    ProviderFailure,
    ProviderResult,
)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"contract_version": "0.2"}, ErrorCode.UNSUPPORTED_VERSION),
        ({"contract_version": "invalid"}, ErrorCode.INVALID_REQUEST),
        ({"request_id": None}, ErrorCode.INVALID_REQUEST),
        ({"messages": []}, ErrorCode.INVALID_REQUEST),
        ({"messages": [{"role": "tool", "content": "unsupported"}]}, ErrorCode.INVALID_REQUEST),
        (
            {"context": [{"id": "a", "text": "first"}, {"id": "a", "text": "second"}]},
            ErrorCode.INVALID_REQUEST,
        ),
        ({"output_schema": {"type": "array"}}, ErrorCode.INVALID_REQUEST),
        ({"output_schema": {"type": 7}}, ErrorCode.INVALID_REQUEST),
        (
            {"output_schema": {"properties": {"x": {"$ref": "https://example.test/schema"}}}},
            ErrorCode.INVALID_REQUEST,
        ),
        ({"output_schema": {"$ref": "#/$defs/missing"}}, ErrorCode.INVALID_REQUEST),
        ({"output_schema": {"type": "object", "$ref": "#/type"}}, ErrorCode.INVALID_REQUEST),
        (
            {"output_schema": {"$dynamicRef": "#/examples/0", "examples": [5]}},
            ErrorCode.INVALID_REQUEST,
        ),
        (
            {"output_schema": {"$ref": "#/examples/0", "examples": [{"type": 5}]}},
            ErrorCode.INVALID_REQUEST,
        ),
        (
            {"output_schema": {"$ref": "#/examples/0", "examples": [{"$ref": "#/missing"}]}},
            ErrorCode.INVALID_REQUEST,
        ),
        (
            {"output_schema": {"$schema": "http://json-schema.org/draft-07/schema#"}},
            ErrorCode.INVALID_REQUEST,
        ),
        ({"provider": "unapproved"}, ErrorCode.INVALID_REQUEST),
    ],
)
def test_invalid_requests_do_not_prepare_or_dispatch(
    settings, fake, request_data, change, expected
):
    provider = fake()
    result = asyncio.run(Gateway(settings, provider).run(request_data | change))
    assert isinstance(result, ErrorResponse)
    assert result.error.code is expected
    assert result.request_id == change.get("request_id", "synthetic-id")
    assert result.model_dump(mode="json").keys() == {
        "contract_version",
        "request_id",
        "status",
        "error",
    }
    assert TypeAdapter(GatewayResponse).validate_json(result.model_dump_json()) == result
    assert provider.events == []


def test_boolean_local_reference_is_supported(settings, fake, request_data):
    request_data["output_schema"] = {"$ref": "#/$defs/any", "$defs": {"any": True}}
    response = asyncio.run(Gateway(settings, fake()).run(request_data))
    assert response.status == "ok"


@pytest.mark.parametrize("blocked", [False, True], ids=["success", "error"])
def test_consumer_decodes_gateway_response_from_json(settings, fake, request_data, blocked):
    result = asyncio.run(
        Gateway(settings, fake(), request_hook=lambda _: not blocked).run(request_data)
    )
    decoded = TypeAdapter(GatewayResponse).validate_json(result.model_dump_json().encode("utf-8"))
    assert decoded == result
    if blocked:
        assert isinstance(decoded, ErrorResponse)
        assert decoded.error.code is ErrorCode.POLICY_BLOCKED
    else:
        assert decoded.status == "ok"
        assert decoded.output == {"answer": "ok"}


def test_invalid_input_does_not_expose_validation_details(settings, fake, request_data, caplog):
    canary = "synthetic-private-input"
    request_data["messages"] = [{"role": "invalid", "content": canary}]
    with caplog.at_level(logging.INFO):
        result = asyncio.run(Gateway(settings, fake()).run(request_data))
    assert result.error.code is ErrorCode.INVALID_REQUEST
    assert canary not in result.model_dump_json()
    assert all(canary not in str(record.__dict__) for record in caplog.records)


def test_request_models_revalidate_and_document_local_refs_work(settings, fake, request_data):
    schema = request_data["output_schema"]
    schema["$defs"] = {"answer": {"type": "string"}}
    schema["properties"]["answer"] = {"$ref": "#/$defs/answer"}
    request = GatewayRequest.model_validate(request_data)
    result = asyncio.run(Gateway(settings, fake()).run(request))
    assert result.status == "ok"
    assert TypeAdapter(GatewayResponse).validate_json(result.model_dump_json()) == result
    request.messages.clear()
    assert (
        asyncio.run(Gateway(settings, fake()).run(request)).error.code is ErrorCode.INVALID_REQUEST
    )


def test_lifecycle_and_guardrail_mutation_are_isolated(settings, fake, request_data):
    events = []
    provider = fake(ProviderResult({"answer": "ok"}, 12, 4), events=events)
    settings = settings.model_copy(
        update={"require_request_hook": True, "require_response_hook": True}
    )

    def request_hook(request):
        events.append("request hook")
        request.messages.clear()
        return True

    async def response_hook(request, output):
        events.append("response hook")
        assert request.messages[0].role == "user"
        assert output == {"answer": "ok"}
        output["answer"] = 123
        return True

    result = asyncio.run(
        Gateway(settings, provider, request_hook=request_hook, response_hook=response_hook).run(
            request_data
        )
    )
    assert events == ["prepare", "request hook", "provider", "response hook"]
    assert result.model_dump(mode="json") == {
        "contract_version": "0.1",
        "request_id": "synthetic-id",
        "status": "ok",
        "output": {"answer": "ok"},
        "model": {"provider": "groq", "model_id": "mock-model", "policy_version": "0.1"},
        "usage": {"input_tokens": 12, "output_tokens": 4},
    }


def _broken_hook(*args):
    raise RuntimeError("private-hook-error-canary")


@pytest.mark.parametrize("phase", ["request", "response"])
@pytest.mark.parametrize(
    ("hook", "expected"),
    [
        (None, ErrorCode.POLICY_ERROR),
        (_broken_hook, ErrorCode.POLICY_ERROR),
        (lambda *args: False, ErrorCode.POLICY_BLOCKED),
        (lambda *args: 1, ErrorCode.POLICY_ERROR),
    ],
)
def test_required_guards_fail_closed(settings, fake, request_data, phase, hook, expected):
    provider = fake()
    settings = settings.model_copy(update={f"require_{phase}_hook": True, "max_retries": 2})
    result = asyncio.run(Gateway(settings, provider, **{f"{phase}_hook": hook}).run(request_data))
    assert result.error.code is expected
    assert "output" not in result.model_dump()
    assert "private-hook-error-canary" not in result.model_dump_json()
    assert len(provider.timeouts) == (1 if phase == "response" and hook is not None else 0)


@pytest.mark.parametrize(
    "value", [{"answer": 10}, {"answer": float("nan")}, {}, [], {"other": "x"}]
)
def test_invalid_output_never_retries_or_reaches_response_hook(settings, fake, request_data, value):
    provider = fake(ProviderResult(value))
    settings = settings.model_copy(update={"max_retries": 2})

    def response_hook(*args):
        pytest.fail("Guardrail received an unvalidated output")

    result = asyncio.run(Gateway(settings, provider, response_hook=response_hook).run(request_data))
    assert result.error.code is ErrorCode.INVALID_OUTPUT
    assert provider.events == ["prepare", "provider"]


@pytest.mark.parametrize(
    ("code", "transient", "delivered"),
    [
        (ErrorCode.PROVIDER_UNAVAILABLE, False, False),
        (ErrorCode.PROVIDER_UNAVAILABLE, True, True),
        (ErrorCode.CONFIGURATION_ERROR, True, False),
        (ErrorCode.INVALID_REQUEST, True, False),
        (ErrorCode.INVALID_OUTPUT, True, False),
        (ErrorCode.POLICY_BLOCKED, True, False),
        (ErrorCode.PROVIDER_ERROR, True, False),
    ],
)
def test_retry_exclusions(settings, fake, request_data, code, transient, delivered):
    provider = fake(ProviderFailure(code, transient=transient, output_delivered=delivered))
    settings = settings.model_copy(update={"max_retries": 2})
    result = asyncio.run(Gateway(settings, provider).run(request_data))
    assert result.error.code is code
    assert len(provider.timeouts) == 1


def test_default_single_attempt(settings, fake, request_data):
    provider = fake(ProviderFailure(ErrorCode.RATE_LIMITED, transient=True))
    result = asyncio.run(Gateway(settings, provider).run(request_data))
    assert result.error.code is ErrorCode.RATE_LIMITED
    assert len(provider.timeouts) == 1


def test_two_retries_are_capped_and_use_backoff_and_retry_after(
    settings, fake, request_data, monkeypatch
):
    windows = []
    delays = []

    def jitter(lower, upper):
        windows.append((lower, upper))
        return lower

    async def sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(lifecycle.random, "uniform", jitter)
    monkeypatch.setattr(lifecycle.asyncio, "sleep", sleep)
    settings = settings.model_copy(update={"max_retries": 2})
    provider = fake(
        ProviderFailure(ErrorCode.RATE_LIMITED, transient=True, retry_after=1.5),
        ProviderFailure(ErrorCode.PROVIDER_TIMEOUT, transient=True),
        ProviderFailure(ErrorCode.PROVIDER_UNAVAILABLE, transient=True),
        ProviderResult({"answer": "must not be reached"}),
    )
    result = asyncio.run(Gateway(settings, provider).run(request_data))
    assert result.error.code is ErrorCode.PROVIDER_UNAVAILABLE
    assert len(provider.timeouts) == 3
    assert windows == [(0.125, 0.25), (0.25, 0.5)]
    assert delays == [1.5, 0.25]
    assert provider.timeouts[0] > provider.timeouts[1] > provider.timeouts[2]


def test_retry_can_recover(settings, fake, request_data, monkeypatch):
    monkeypatch.setattr(lifecycle.random, "uniform", lambda *args: 0)
    provider = fake(
        ProviderFailure(ErrorCode.PROVIDER_UNAVAILABLE, transient=True),
        ProviderResult({"answer": "recovered"}),
    )
    settings = settings.model_copy(update={"max_retries": 1})
    result = asyncio.run(Gateway(settings, provider).run(request_data))
    assert result.status == "ok"
    assert result.output == {"answer": "recovered"}
    assert len(provider.timeouts) == 2


def test_retry_after_exceeding_deadline_never_waits_or_dispatches_again(
    settings, fake, request_data
):
    provider = fake(ProviderFailure(ErrorCode.RATE_LIMITED, transient=True, retry_after=60))
    settings = settings.model_copy(update={"timeout_ms": 100, "max_retries": 2})
    result = asyncio.run(Gateway(settings, provider).run(request_data))
    assert result.error.code is ErrorCode.RATE_LIMITED
    assert len(provider.timeouts) == 1


def test_shared_deadline_cancels_a_later_attempt(settings, fake, request_data, monkeypatch):
    monkeypatch.setattr(lifecycle.random, "uniform", lambda *args: 0)

    async def slow_attempt():
        await asyncio.sleep(60)

    provider = fake(ProviderFailure(ErrorCode.PROVIDER_UNAVAILABLE, transient=True), slow_attempt)
    settings = settings.model_copy(update={"timeout_ms": 100, "max_retries": 2})
    started = time.monotonic()
    result = asyncio.run(Gateway(settings, provider).run(request_data))
    assert result.error.code is ErrorCode.PROVIDER_TIMEOUT
    assert time.monotonic() - started < 1
    assert len(provider.timeouts) == 2


def test_gateway_logs_exclude_payload_request_id_and_raw_errors(
    settings, fake, request_data, caplog
):
    provider = fake(RuntimeError("private-provider-error-canary"))
    request_data["request_id"] = "private-request-id-canary"
    request_data["messages"][0]["content"] = "private-prompt-canary"
    caplog.set_level(logging.DEBUG)
    result = asyncio.run(Gateway(settings, provider).run(request_data))
    assert result.error.code is ErrorCode.PROVIDER_ERROR
    record = next(record for record in caplog.records if record.name == lifecycle.__name__)
    assert record.correlation_digest and record.gateway_error == "PROVIDER_ERROR"
    for canary in (
        "private-provider-error-canary",
        "private-request-id-canary",
        "private-prompt-canary",
    ):
        assert canary not in repr(record.__dict__)
    assert "private-provider-error-canary" not in result.model_dump_json()


@pytest.mark.parametrize("value", ["3", "-1", "no"])
def test_settings_reject_invalid_retry_limits(monkeypatch, value):
    monkeypatch.setenv("EZCARE_MODEL_ID", "mock-model")
    monkeypatch.setenv("EZCARE_ALLOWED_MODEL_IDS", "mock-model")
    monkeypatch.setenv("EZCARE_MAX_RETRIES", value)
    with pytest.raises(ConfigurationError):
        GatewaySettings.from_env()


def test_environment_settings_and_allowlist(monkeypatch):
    monkeypatch.setenv("EZCARE_MODEL_ID", "mock-model")
    monkeypatch.setenv("EZCARE_ALLOWED_MODEL_IDS", "other-model, mock-model")
    monkeypatch.setenv("EZCARE_TIMEOUT_MS", "250")
    monkeypatch.setenv("EZCARE_MAX_RETRIES", "2")
    monkeypatch.setenv("EZCARE_REQUIRE_RESPONSE_HOOK", "true")
    settings = GatewaySettings.from_env()
    assert settings.model_id == "mock-model"
    assert settings.timeout_ms == 250
    assert settings.max_retries == 2
    assert settings.require_response_hook is True
    monkeypatch.setenv("EZCARE_MODEL_ID", "unapproved-model-canary")
    with pytest.raises(ConfigurationError) as error:
        GatewaySettings.from_env()
    assert "unapproved-model-canary" not in str(error.value)


def test_settings_copied_without_validation_cannot_raise_retry_cap(settings, fake):
    with pytest.raises(ConfigurationError):
        Gateway(settings.model_copy(update={"max_retries": 9}), fake())


def test_injected_provider_can_use_the_same_public_interface(settings, fake, request_data):
    provider = fake()
    provider.name = "another-provider"
    wrong_provider = asyncio.run(Gateway(settings, provider).run(request_data))
    assert wrong_provider.error.code is ErrorCode.CONFIGURATION_ERROR
    assert provider.events == []

    settings = settings.model_copy(update={"provider": provider.name})
    result = asyncio.run(Gateway(settings, provider).run(request_data))
    assert result.status == "ok"
    assert result.model.provider == "another-provider"
