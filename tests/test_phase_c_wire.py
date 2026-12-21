import asyncio
import json

import httpx
from test_groq_provider import completion

import ezcare_gateway.groq_provider as adapter
from ezcare_gateway import Gateway, GatewayRequest, GroqProvider


def test_structured_wire_suppresses_reasoning_and_keeps_local_contract(
    settings, request_data, monkeypatch
):
    captured = []

    def response(request):
        captured.append(json.loads(request.content))
        response = completion()
        body = json.loads(response.content)
        body["model"] = "openai/gpt-oss-20b"
        return httpx.Response(200, json=body)

    monkeypatch.setattr(
        adapter,
        "DefaultAsyncHttpxClient",
        lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(response), **kw),
    )
    config = settings.model_copy(
        update={
            "model_id": "openai/gpt-oss-20b",
            "allowed_model_ids": frozenset({"openai/gpt-oss-20b"}),
        }
    )

    async def run():
        async with GroqProvider("synthetic-test-key", structured_outputs=True) as provider:
            return await Gateway(config, provider).run(request_data)

    result = asyncio.run(run())
    assert result.status == "ok"
    body = captured[0]
    assert body["include_reasoning"] is False and body["reasoning_effort"] == "low"
    assert (
        body["response_format"]["type"] == "json_schema"
        and body["response_format"]["json_schema"]["strict"] is True
    )
    assert body["tool_choice"] == "none" and body["stream"] is False


def test_wire_inlines_references_but_local_constraints_still_reject(
    settings, request_data, monkeypatch
):
    captured = []

    def response(request):
        captured.append(json.loads(request.content))
        body = json.loads(completion().content)
        body["model"] = "openai/gpt-oss-20b"
        body["choices"][0]["message"]["content"] = json.dumps({"numbers": [-1, -1]})
        return httpx.Response(200, json=body)

    monkeypatch.setattr(
        adapter,
        "DefaultAsyncHttpxClient",
        lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(response), **kw),
    )
    schema = {
        "type": "object",
        "properties": {
            "numbers": {"type": "array", "uniqueItems": True, "items": {"$ref": "#/$defs/Number"}}
        },
        "$defs": {"Number": {"type": "integer", "minimum": 0}},
        "required": ["numbers"],
        "additionalProperties": False,
    }
    request = GatewayRequest.model_validate({**request_data, "output_schema": schema})
    config = settings.model_copy(
        update={
            "model_id": "openai/gpt-oss-20b",
            "allowed_model_ids": frozenset({"openai/gpt-oss-20b"}),
        }
    )

    async def run():
        async with GroqProvider("synthetic-test-key", structured_outputs=True) as provider:
            return await Gateway(config, provider).run(request)

    result = asyncio.run(run())
    assert result.status == "error" and result.error.code.value == "INVALID_OUTPUT"
    wire = captured[0]["response_format"]["json_schema"]["schema"]
    assert wire["properties"]["numbers"]["items"] == {"type": "integer"}
    assert "uniqueItems" not in wire["properties"]["numbers"]
    assert request.output_schema == schema and schema["$defs"]["Number"]["minimum"] == 0
