import asyncio
import json

import httpx
import pytest

from ezcare_gateway import ConfigurationError, Gateway, GatewaySettings, OllamaProvider


def packet(text, *, done=False, **extra):
    return (
        json.dumps(
            {
                "model": "medgemma2:e4b",
                "done": done,
                "message": {"role": "assistant", "content": text},
                **(
                    {"done_reason": "stop", "prompt_eval_count": 42, "eval_count": 12}
                    if done
                    else {}
                ),
                **extra,
            }
        )
        + "\n"
    )


def request():
    return {
        "contract_version": "0.1",
        "request_id": "synthetic-ollama",
        "task": "test",
        "messages": [{"role": "user", "content": "Reply with the check result."}],
        "output_schema": {
            "type": "object",
            "properties": {"ok": {"type": "boolean"}},
            "required": ["ok"],
            "additionalProperties": False,
        },
    }


def dispatch(handler, model="medgemma2:e4b"):
    async def run():
        provider = OllamaProvider(context_size=2048, transport=httpx.MockTransport(handler))
        settings = GatewaySettings(
            provider="ollama",
            model_id=model,
            allowed_model_ids={model},
            max_input_tokens=1536,
            max_output_tokens=128,
        )
        try:
            return await Gateway(settings, provider).run(request())
        finally:
            await provider.close()

    return asyncio.run(run())


def test_local_ndjson_is_buffered_and_validated_before_delivery():
    def handler(req):
        assert str(req.url) == "http://127.0.0.1:11434/api/chat"
        payload = json.loads(req.content)
        assert payload["stream"] and payload["think"] is False
        assert payload["options"] == {
            "num_ctx": 2048,
            "num_gpu": 0,
            "num_predict": 128,
            "temperature": 0,
        }
        assert payload["format"] == request()["output_schema"]
        return httpx.Response(200, text=packet('{"ok":') + packet("true}", done=True))

    answer = dispatch(handler)
    assert answer.output == {"ok": True}
    assert answer.usage.input_tokens == 42
    assert answer.usage.output_tokens == 12


@pytest.mark.parametrize(
    "wire",
    [
        packet('{"ok":true}'),
        packet('{"ok":"yes"}', done=True),
        packet('{"ok":true}', done=True, remote_host="cloud.example.test"),
        packet(
            '{"ok":true}',
            done=True,
            message={"role": "assistant", "content": '{"ok":true}', "tool_calls": [{}]},
        ),
        packet('{"ok":true}', done=True, done_reason="length"),
    ],
)
def test_rejects_incomplete_wrong_or_remote_output(wire):
    answer = dispatch(lambda _: httpx.Response(200, text=wire))
    assert answer.error.code == "INVALID_OUTPUT"


def test_cloud_models_and_remote_or_proxy_addresses_are_rejected():
    assert (
        dispatch(lambda _: pytest.fail("No request expected"), "medgemma2:cloud").error.code
        == "CONFIGURATION_ERROR"
    )
    with pytest.raises(ConfigurationError):
        OllamaProvider("http://127.0.0.1.example.test:11434")
    with pytest.raises(ConfigurationError):
        OllamaProvider("http://user:pass@127.0.0.1:11434")
