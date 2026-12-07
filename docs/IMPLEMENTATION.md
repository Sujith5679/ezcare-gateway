# EzCare Gateway V0.1 implementation

EzCare Gateway is an in-process asynchronous Python package. `Gateway.run()` takes a Contract 0.1 request and returns one validated success or error. The caller constructs a `Gateway` with trusted settings, a provider adapter, and optional policy hooks. The gateway owns provider execution and result validation. The caller owns authorization, the context sent to the model, and any actions taken with the result. [Approved gateway contract](CONTRACT.md)

## Source files

| File | Role |
| --- | --- |
| [`__init__.py`](../src/ezcare_gateway/__init__.py) | Exports the public API, including `Gateway`, request and response models, provider types, and error codes. |
| [`config.py`](../src/ezcare_gateway/config.py) | `GatewaySettings.from_env()` reads configuration and validates the model allowlist, timeout, token budgets, hook requirements, and retry limit. |
| [`models.py`](../src/ezcare_gateway/models.py) | `GatewayRequest` validates the request envelope and unique context IDs. `SuccessResponse` and `ErrorResponse` form the `GatewayResponse` union, discriminated by `status`. |
| [`errors.py`](../src/ezcare_gateway/errors.py) | `ErrorCode` and `ERROR_MESSAGES` define the stable public failures. `ConfigurationError` covers settings that cannot be loaded. |
| [`schemas.py`](../src/ezcare_gateway/schemas.py) | `output_validator()` checks the schema and its references and builds a Draft 2020-12 validator with a local registry. |
| [`provider.py`](../src/ezcare_gateway/provider.py) | `Provider.prepare()` is the adapter protocol. It returns an asynchronous one-attempt callable. `ProviderResult` carries a JSON candidate and usage. `ProviderFailure` carries safe classification and retry information. |
| [`groq_provider.py`](../src/ezcare_gateway/groq_provider.py) | `GroqProvider` manages the SDK client. `prepare()` builds the messages and checks the input budget. `_parse_completion()` and `_status_failure()` convert SDK responses and errors into gateway types. |
| [`gateway.py`](../src/ezcare_gateway/gateway.py) | `Gateway.run()` owns the overall deadline and safe error envelope. `_run()` orders validation and hooks. `_invoke()` manages retries. |

## Request lifecycle

1. `Gateway.run()` starts a monotonic deadline. `_validate_request()` checks the contract version and parses the Pydantic envelope. `output_validator()` checks the caller-owned output schema before dispatch.
2. `_run()` checks the configured provider and required hooks. The adapter prepares the request locally. Groq receives the schema as part of its JSON instruction and context in a separate message labelled as untrusted data. The adapter checks the serialized message size with framing headroom and passes the configured output token cap to the SDK.
3. The request hook receives a copy of the validated request before the first provider attempt. A missing mandatory hook, an exception, or a value other than `True` or `False` fails closed. `False` blocks the request.
4. `_invoke()` calls the prepared adapter with the time remaining on the shared deadline. The Groq adapter sets SDK retries to zero and requests JSON Object Mode with tools and streaming disabled. The gateway defaults to zero retries and allows up to two retries for classified transient failures. Backoff uses jitter and honors `Retry-After` as a minimum. When that wait cannot fit, the latest classified failure is returned.
5. `_parse_completion()` checks the completion status and parses the candidate. `_run()` validates the JSON object using the local schema before invoking the response hook with copies of the request and output. A denied or failed response hook produces an error without the candidate.
6. `run()` returns the result with an echoed request ID, version and status. Operational logs include a request ID digest and exclude the prompt, context, output, key and raw provider error. The async provider context manager closes the client when control exits the context.

## Design and dependencies

The provider protocol and injected adapter give the gateway one stable call path. This lets tests substitute an adapter without changing the request contract. Local preparation and outbound execution are separate so the gateway can apply policy and the same retry rule to every attempt. The response schema is enforced after JSON parsing so syntax-level support from Groq does not determine acceptance.

[Package metadata](../pyproject.toml) pins Pydantic for models and configuration, jsonschema and referencing for local schema checks, Groq for the async SDK, and HTTPX for transport errors and HTTP transport mocks. Setuptools builds the package. pytest runs tests and Ruff checks lint and formatting. The provider uses a task-local flag to suppress SDK diagnostics on sensitive request paths. The covered logger names depend on SDK internals and warrant retesting when upgrading the SDK.

## Offline verification

After remediation, the full offline suite on Windows with Python 3.13.17 reported **89 passed, 0 failed, 0 skipped** in both the developer environment and an isolated install of a freshly built wheel. Ruff lint and format checks and `pip check` passed. Python 3.11 was unavailable. [Release verification and dependencies](RELEASE.md)

- [`tests/conftest.py`](../tests/conftest.py) supplies synthetic requests and a fake provider and fails the suite on unmocked asynchronous HTTP.
- [`tests/test_gateway.py`](../tests/test_gateway.py) checks response shapes, schema and request validation, guardrail order and fail-closed behavior, provider substitution, attempt limits, backoff, deadline handling, and log redaction.
- [`tests/test_groq_provider.py`](../tests/test_groq_provider.py) exercises the official SDK against mock HTTP responses. It verifies the outbound options, error mapping, `Retry-After`, malformed and tool-bearing outputs, and sensitive data redaction at debug log level.
- [`tests/test_smoke_groq.py`](../tests/test_smoke_groq.py) covers the offline default, both quote styles, generic model selection, and one-attempt execution with a mocked transport.
- A separate mocked audit probe confirmed that an HTTP redirect produced a typed error, stayed on the original host, and closed the mock transport on context exit.

## Contract review

The offline checks cover the versioned result, provider abstraction, guardrails before dispatch and delivery, classified retries, no fallback, and sanitized errors. The audit found the following gaps and limits.

| Finding | Observed behavior |
| --- | --- |
| Schema preflight | Resolved targets must be valid Draft 2020-12 schemas. Preflight follows references in resolved targets and rejects invalid targets with `INVALID_REQUEST` before adapter preparation. |
| Request-hook acceptance | Denial prevents every outbound attempt. Adapter preparation may run first and must be local and free of side effects. |
| Cooperative deadline | The shared deadline governs asynchronous execution and cooperative cancellation. Synchronous validation, preparation, and hooks must be bounded and nonblocking. |
| Approximate input budget | The adapter estimates the input budget using serialized bytes and framing headroom. Model-specific token counting is outside this estimate. |
| Consumer decoding and diagnostics | Decode serialized success and error results with `TypeAdapter(GatewayResponse).validate_json(wire_json)`. Log only a generic message or allowlisted error types from direct Pydantic validation, using `errors(include_input=False, include_context=False)`. Gateway-controlled errors use fixed messages. |

The recorded live smoke test passed with HTTP 200. Core consumer verification and the release pin remain open.

## Model and smoke test

The [smoke script](../scripts/smoke_groq.py) reads the configured model, allowlist, and credential. It supports shell variables and the ignored local `.env`, including values with matching single or double quotes. The default command prepares the synthetic request locally with zero provider attempts. An approved `--live` run sends one gateway request with retries disabled. [Manual smoke test](../README.md#basic-usage-and-manual-groq-smoke-test)

## Live smoke verification

On 2026-12-07 the owner confirmed Free Plan quota for the configured model. The run verified that `.env` was ignored and untracked without displaying its contents. The documented synthetic request ran with observational hooks to confirm order and count attempts. Gateway, SDK, and transport retries were disabled.

| Check | Observed result |
| --- | --- |
| Requested model | `openai/gpt-oss-20b` |
| Live provider attempts | 1 |
| Groq HTTP response | 401 Unauthorized |
| Sanitized gateway result | `CONFIGURATION_ERROR` |
| Gateway latency | 107.68 ms, including the failed provider attempt |
| Model output and token usage | No model output or usage was returned |
| Guardrails | The request hook accepted the synthetic input before dispatch. The response hook had no candidate to check. |
| Validation | Local request and schema preflight passed. With mocked HTTP the expected JSON passed output validation and reached the response hook. This initial attempt ended before a live completion. |

The separately authorized recheck made one request with the same model and retry limits. Groq returned HTTP 401 with provider code `invalid_api_key`. Gateway returned `CONFIGURATION_ERROR` in 211.02 ms. The request guardrail ran before dispatch. Model output, usage, and the live response guardrail remained unavailable.

A local inspection found matching quotes around the credential. The previous README script passed those characters through to the SDK. The new script strips the quotes when loading `.env`. The actual local configuration passed with zero provider attempts, and a mock verified an unquoted authorization header. [Groq API error codes](https://console.groq.com/docs/errors#client-error-codes)

The approved run of `scripts/smoke_groq.py --live` with the corrected loader succeeded.

| Check | Observed result |
| --- | --- |
| Requested model | `openai/gpt-oss-20b` |
| Provider attempts | 1, with retries disabled and no fallback |
| Authentication | HTTP 200 from Groq |
| Structured response | `{"answer":"hello"}` |
| Validation and guardrails | Request guardrail accepted before dispatch. JSON normalization and schema validation passed before the response guardrail accepted. |
| Gateway latency | 372.61 ms |
| Token usage | 142 input, 64 output, 206 total |
