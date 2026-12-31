# EzCare gateway

The in-process `0.2.0rc2` package adds local identifier recognizers and rechecks the application’s outbound authorization before each Groq attempt and before accepting its response. Existing structured API consumers can continue to use contract 0.1. [Chat contract](docs/CHAT_CONTRACT.md)

Phase C adds optional strict JSON schema transport and suppresses GPT-OSS reasoning while retaining contract 0.1. Core owns explicit live execution authorization and clinical boundaries: [setup, bounds and actual results](../ezcare%20core/docs/PHASE_C.md). Existing offline defaults remain available.

Phase B cleanup separates validation/policy, provider execution and Groq payload parsing while preserving contract 0.1 and all public imports. **89 offline checks passed**, plus Core consumer checks. [Folder ownership and limits](docs/ARCHITECTURE.md) - [Canonical roadmap](../ezcare%20core/docs/ROADMAP.md). Actual Groq integration is Phase C and has not started; no live call or release is authorized by this cleanup.


EzCare Gateway is an in-process, asynchronous Python package for structured LLM responses. V0.1 uses one selected Groq model and validates the returned JSON locally. Callers supply any domain policies as guardrail hooks and own authorization and actions.

See the [V0.1 contract](docs/CONTRACT.md), [implementation guide](docs/IMPLEMENTATION.md), [plan](PLAN.md) and [status](STATUS.md).

EzCare Gateway is licensed under [Apache-2.0](LICENSE).

## Installation and offline checks

Use Python 3.11 or newer. From `ezcare gateway` in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pip wheel --no-deps --wheel-dir dist .
```

Package code lives in `src/ezcare_gateway/`, offline tests in `tests/`, and the manual smoke script in `scripts/`. For editable integration from a sibling checkout, pass the gateway's local path to `pip install -e`. For stable integration, pin the approved release wheel to its exact version.

The test suite uses fakes and mocked HTTP transport and requires no Groq credentials. [GitHub Actions](.github/workflows/ci.yml) builds and installs the wheel, then runs the tests and Ruff on Python 3.11 and 3.13.

## Configuration

[.env.example](.env.example) lists settings to export in your shell or inject through your application's secret management. The package reads process environment variables. Keep the Groq key outside source files.

| Setting | Purpose |
| --- | --- |
| `GROQ_API_KEY` | Required to call Groq. |
| `EZCARE_MODEL_ID`, `EZCARE_ALLOWED_MODEL_IDS` | Selected, approved model ID and a comma-separated allowlist. Both are required. |
| `EZCARE_POLICY_VERSION` | Caller policy identifier for results and logs. Default `0.1`. |
| `EZCARE_TIMEOUT_MS` | Overall deadline for asynchronous execution and cooperative cancellation. Default `10000`. Synchronous validation and hooks must remain bounded and nonblocking. |
| `EZCARE_MAX_INPUT_TOKENS`, `EZCARE_MAX_OUTPUT_TOKENS` | Default `8192` and `512`. The input budget is an approximate estimate based on serialized message bytes and framing headroom, with no model-specific token counting. Groq receives the output cap directly. |
| `EZCARE_MAX_RETRIES` | Defaults to `0`. Values `1` and `2` allow that many additional attempts within the deadline for classified transient failures only. |
| `EZCARE_REQUIRE_REQUEST_HOOK`, `EZCARE_REQUIRE_RESPONSE_HOOK` | Set to `true` to make the corresponding caller hook mandatory. An absent or failing required hook blocks the request. Defaults are `false`. |

Pass `request_hook` or `response_hook` to `Gateway(...)`. Each returns `True` to allow or `False` to block and may be synchronous or asynchronous. Synchronous hooks must be bounded and nonblocking. Request rejection prevents all outbound provider attempts. A response hook receives a copy of validated output.

## Consumer integration

Use the typed result of `Gateway.run()` directly in-process. For serialized responses, use the JSON wire representation.

```python
from pydantic import TypeAdapter

from ezcare_gateway import GatewayResponse

wire_json = result.model_dump_json()
decoded = TypeAdapter(GatewayResponse).validate_json(wire_json)
```

This convention handles both success and error responses with strict validation. For direct Pydantic validation failures, log a generic message or an allowlisted error type obtained from `exc.errors(include_input=False, include_context=False)`. Avoid logging full exceptions or arbitrary error locations or messages.

## Basic usage and manual Groq smoke test

From `ezcare gateway`, set `GROQ_API_KEY`, `EZCARE_MODEL_ID`, and `EZCARE_ALLOWED_MODEL_IDS` for an allowlisted Groq model that supports JSON Object Mode. The [smoke script](scripts/smoke_groq.py) reads settings from the shell and uses values from the ignored local `.env` when present. It accepts plain values or values enclosed in matching single or double quotes. [Groq JSON Object Mode](https://console.groq.com/docs/structured-outputs#json-object-mode)

```powershell
.\.venv\Scripts\python.exe scripts/smoke_groq.py
```

The default command checks local configuration without contacting Groq. After live-test approval, add `--live` to send one synthetic JSON request with retries disabled. The script reports a sanitized gateway error or prints `ok {'answer': 'hello'}`.

The official package release is gated by the [release checklist](docs/RELEASE.md).
