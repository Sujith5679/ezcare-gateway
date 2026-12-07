import httpx
import pytest

from ezcare_gateway import GatewaySettings, ProviderResult


class FakeProvider:
    name = "groq"

    def __init__(self, *outcomes, events=None):
        self.outcomes = list(outcomes) or [ProviderResult({"answer": "ok"}, 12, 4)]
        self.events = [] if events is None else events
        self.timeouts = []

    def prepare(self, request, settings):
        self.events.append("prepare")

        async def invoke(timeout):
            self.events.append("provider")
            self.timeouts.append(timeout)
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            if callable(outcome):
                return await outcome()
            return outcome

        return invoke


@pytest.fixture
def fake():
    return FakeProvider


@pytest.fixture
def settings():
    return GatewaySettings(model_id="mock-model", allowed_model_ids={"mock-model"})


@pytest.fixture
def request_data():
    return {
        "contract_version": "0.1",
        "request_id": "synthetic-id",
        "task": "example",
        "messages": [{"role": "user", "content": "Return a synthetic example."}],
        "output_schema": {
            "type": "object",
            "properties": {"answer": {"type": "string"}},
            "required": ["answer"],
            "additionalProperties": False,
        },
    }


@pytest.fixture(autouse=True)
def disable_network(monkeypatch):
    async def reject_network(*args, **kwargs):
        pytest.fail("A test attempted an unmocked network request")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reject_network)
