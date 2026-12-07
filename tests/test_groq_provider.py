import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

import ezcare_gateway.groq_provider as adapter
from ezcare_gateway import ErrorCode, Gateway, GroqProvider


@pytest.fixture
def mock_sdk(monkeypatch):
    def install(handler):
        def client(**kwargs):
            return httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(adapter, "DefaultAsyncHttpxClient", client)

    return install


def run_groq(settings, request, key="synthetic-test-key"):
    async def run():
        async with GroqProvider(key) as provider:
            return await Gateway(settings, provider).run(request)

    return asyncio.run(run())


def completion(content='{"answer":"ok"}', *, finish_reason="stop", message_fields=None, usage=True):
    body = {
        "id": "mock-completion",
        "object": "chat.completion",
        "created": 0,
        "model": "mock-model",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": content, **(message_fields or {})},
            },
        ],
    }
    if usage:
        body["usage"] = {"prompt_tokens": 123, "completion_tokens": 10, "total_tokens": 133}
    return httpx.Response(200, json=body)


def test_sdk_payload_and_usage(settings, request_data, mock_sdk):
    requests = []

    def respond(request):
        requests.append(request)
        return completion()

    mock_sdk(respond)
    request_data["context"] = [{"id": "doc-1", "text": "synthetic-context"}]
    result = run_groq(settings, request_data)
    assert result.status == "ok"
    assert result.output == {"answer": "ok"}
    assert result.usage.model_dump() == {"input_tokens": 123, "output_tokens": 10}
    assert len(requests) == 1
    request = requests[0]
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer synthetic-test-key"
    assert request.headers["x-stainless-retry-count"] == "0"
    body = json.loads(request.content)
    assert body["model"] == "mock-model"
    assert body["response_format"] == {"type": "json_object"}
    assert body["max_completion_tokens"] == settings.max_output_tokens
    assert body["stream"] is False
    assert body["tool_choice"] == "none"
    assert "tools" not in body
    assert body["messages"][0]["role"] == "system"
    assert "additionalProperties" in body["messages"][0]["content"]
    assert body["messages"][1]["role"] == "user"
    assert "synthetic-context" in body["messages"][1]["content"]
    assert body["messages"][2] == request_data["messages"][0]


def test_missing_usage_is_reported_as_null(settings, request_data, mock_sdk):
    mock_sdk(lambda request: completion(usage=False))
    result = run_groq(settings, request_data)
    assert result.usage.model_dump() == {"input_tokens": None, "output_tokens": None}


def test_no_sdk_dispatch_without_credentials_or_over_budget(settings, request_data, mock_sdk):
    mock_sdk(lambda request: pytest.fail("Unexpected SDK dispatch"))
    assert run_groq(settings, request_data, key=None).error.code is ErrorCode.CONFIGURATION_ERROR
    assert (
        run_groq(settings, request_data, key="invalid key\n").error.code
        is ErrorCode.CONFIGURATION_ERROR
    )
    settings = settings.model_copy(update={"max_input_tokens": 50})
    assert run_groq(settings, request_data).error.code is ErrorCode.INVALID_REQUEST


@pytest.mark.parametrize(
    ("status", "code", "transient", "provider_code"),
    [
        (401, ErrorCode.CONFIGURATION_ERROR, False, None),
        (403, ErrorCode.CONFIGURATION_ERROR, False, None),
        (408, ErrorCode.PROVIDER_TIMEOUT, True, None),
        (429, ErrorCode.RATE_LIMITED, True, None),
        (429, ErrorCode.RATE_LIMITED, False, "insufficient_quota"),
        (500, ErrorCode.PROVIDER_UNAVAILABLE, True, None),
        (500, ErrorCode.INVALID_OUTPUT, False, "json_validate_failed"),
        (502, ErrorCode.PROVIDER_UNAVAILABLE, True, None),
        (503, ErrorCode.PROVIDER_UNAVAILABLE, True, None),
        (504, ErrorCode.PROVIDER_UNAVAILABLE, True, None),
        (501, ErrorCode.PROVIDER_UNAVAILABLE, False, None),
        (400, ErrorCode.INVALID_OUTPUT, False, "json_validate_failed"),
        (400, ErrorCode.PROVIDER_ERROR, False, None),
    ],
)
def test_status_mapping_and_sdk_does_not_retry(
    settings, request_data, mock_sdk, monkeypatch, status, code, transient, provider_code
):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(
            status, json={"error": {"message": "private-error", "code": provider_code}}
        )

    mock_sdk(respond)
    monkeypatch.setattr("ezcare_gateway.gateway.random.uniform", lambda *args: 0)
    assert run_groq(settings, request_data).error.code is code
    assert len(calls) == 1
    calls.clear()
    settings = settings.model_copy(update={"max_retries": 2})
    assert run_groq(settings, request_data).error.code is code
    assert len(calls) == (3 if transient else 1)
    assert all(call.headers["x-stainless-retry-count"] == "0" for call in calls)


@pytest.mark.parametrize(
    ("exception", "code"),
    [
        (httpx.ReadTimeout, ErrorCode.PROVIDER_TIMEOUT),
        (httpx.ConnectError, ErrorCode.PROVIDER_UNAVAILABLE),
    ],
)
def test_network_and_timeout_errors(settings, request_data, mock_sdk, exception, code):
    def respond(request):
        raise exception("private-transport-error", request=request)

    mock_sdk(respond)
    assert run_groq(settings, request_data).error.code is code


@pytest.mark.parametrize(
    "make_response",
    [
        lambda: completion("invalid JSON"),
        lambda: completion("{}"),
        lambda: completion(None),
        lambda: completion(finish_reason="length"),
        lambda: completion(message_fields={"refusal": "refused"}),
        lambda: completion(message_fields={"executed_tools": [{"type": "search"}]}),
        lambda: completion(
            message_fields={
                "tool_calls": [
                    {
                        "id": "x",
                        "type": "function",
                        "function": {"name": "publish", "arguments": "{}"},
                    }
                ]
            }
        ),
        lambda: httpx.Response(
            200, content=b"broken HTTP response body", headers={"Content-Type": "application/json"}
        ),
    ],
)
def test_malformed_and_refused_responses_are_final(settings, request_data, mock_sdk, make_response):
    calls = []

    def respond(request):
        calls.append(request)
        return make_response()

    mock_sdk(respond)
    settings = settings.model_copy(update={"max_retries": 2})
    result = run_groq(settings, request_data)
    assert result.error.code is ErrorCode.INVALID_OUTPUT
    assert len(calls) == 1


def test_sdk_retry_after_is_not_shortened(settings, request_data, mock_sdk):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(
            429, json={"error": {"message": "limited"}}, headers={"Retry-After": "120"}
        )

    mock_sdk(respond)
    settings = settings.model_copy(update={"max_retries": 2})
    assert run_groq(settings, request_data).error.code is ErrorCode.RATE_LIMITED
    assert len(calls) == 1


def test_retry_after_http_date_and_invalid_values():
    now = datetime.now(UTC)
    date = format_datetime(now + timedelta(seconds=60), usegmt=True)
    assert 58 < adapter._retry_after_seconds(date) <= 60
    assert adapter._retry_after_seconds("5") == 5
    for value in (None, "", "invalid", "-5", "nan", "inf"):
        assert adapter._retry_after_seconds(value) is None


def test_secret_and_payload_are_absent_even_with_sdk_debug_logs(
    settings, request_data, mock_sdk, caplog
):
    caplog.set_level(logging.DEBUG)
    request_data["messages"][0]["content"] = "synthetic-private-prompt"
    request_data["context"] = [{"id": "x", "text": "synthetic-private-context"}]

    def respond(request):
        assert b"synthetic-private-prompt" in request.content
        return httpx.Response(401, json={"error": {"message": "synthetic-private-provider-error"}})

    mock_sdk(respond)
    result = run_groq(settings, request_data, key="synthetic-private-api-key")
    assert result.error.code is ErrorCode.CONFIGURATION_ERROR
    captured = result.model_dump_json() + repr([record.__dict__ for record in caplog.records])
    for canary in (
        "synthetic-private-prompt",
        "synthetic-private-context",
        "synthetic-private-provider-error",
        "synthetic-private-api-key",
    ):
        assert canary not in captured
    assert not any(record.name.startswith("groq.") for record in caplog.records)
