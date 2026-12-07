import json
import runpy
from pathlib import Path

import httpx
import pytest

from ezcare_gateway import groq_provider

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "smoke_groq.py"
_MODEL = "another-json-model"
_KEY = "synthetic-offline-key"


@pytest.fixture
def main(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in (
        "GROQ_API_KEY",
        "EZCARE_MODEL_ID",
        "EZCARE_ALLOWED_MODEL_IDS",
        "EZCARE_MAX_RETRIES",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EZCARE_REQUIRE_REQUEST_HOOK", "true")
    monkeypatch.setenv("EZCARE_REQUIRE_RESPONSE_HOOK", "true")
    return runpy.run_path(str(_SCRIPT))["main"]


def write_env(key: str) -> None:
    Path(".env").write_text(
        f"GROQ_API_KEY={key}\nEZCARE_MODEL_ID={_MODEL}\n"
        f"EZCARE_ALLOWED_MODEL_IDS={_MODEL}\nEZCARE_MAX_RETRIES=2\n",
        encoding="utf-8",
    )


def replace_transport(monkeypatch, handler):
    client = groq_provider.DefaultAsyncHttpxClient

    def mocked_client(**kwargs):
        return client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(groq_provider, "DefaultAsyncHttpxClient", mocked_client)


def test_default_smoke_is_local(main, monkeypatch, capsys):
    write_env(f'"{_KEY}"')
    replace_transport(monkeypatch, lambda request: pytest.fail("Unexpected network attempt"))
    assert main([]) == 0
    assert "Provider attempts: 0" in capsys.readouterr().out


@pytest.mark.parametrize("quote", ["", "'", '"'])
def test_live_mode_accepts_any_configured_model_and_unquotes_key(main, monkeypatch, capsys, quote):
    write_env(f"{quote}{_KEY}{quote}")
    attempts = []

    def respond(request):
        attempts.append(1)
        assert request.headers["authorization"] == f"Bearer {_KEY}"
        assert request.headers["x-stainless-retry-count"] == "0"
        assert json.loads(request.content)["model"] == _MODEL
        return httpx.Response(
            200,
            json={
                "id": "synthetic",
                "created": 0,
                "model": _MODEL,
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": '{"answer":"hello"}'},
                    }
                ],
            },
        )

    replace_transport(monkeypatch, respond)
    assert main(["--live"]) == 0
    assert len(attempts) == 1
    assert _KEY not in capsys.readouterr().out


def test_invalid_quoted_configuration_stops_before_dispatch(main, monkeypatch, capsys):
    write_env(f'"{_KEY}')
    replace_transport(monkeypatch, lambda request: pytest.fail("Unexpected network attempt"))
    assert main(["--live"]) == 1
    output = capsys.readouterr().out
    assert "Invalid local smoke configuration." in output
    assert _KEY not in output


def test_live_mode_does_not_retry_when_provider_is_unavailable(main, monkeypatch, capsys):
    write_env(_KEY)
    attempts = []

    def respond(request):
        attempts.append(1)
        return httpx.Response(503, json={"error": {"message": "synthetic outage"}})

    replace_transport(monkeypatch, respond)
    assert main(["--live"]) == 1
    assert len(attempts) == 1
    assert "PROVIDER_UNAVAILABLE" in capsys.readouterr().out
