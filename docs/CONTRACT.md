# Gateway contract 0.1

Core calls the V0.1 gateway in-process and receives one complete result. Groq is the initial network provider. The contract version is independent of the package version. Reject unsupported versions before calling an adapter. Breaking contract changes require a new contract version and coordinated consumer tests.

The Ollama adapter accepts a loopback origin and an explicitly chosen local
model. It buffers the native NDJSON stream, enforces a wire-size bound and
hands the complete JSON candidate to the same Gateway output validator. Core
chooses context length, deadline and limits. The public contract returns one
validated result.

## Request and result

| Request field | Shape and constraints |
| --- | --- |
| `contract_version` | String with exact value `"0.1"`. |
| `request_id` | Opaque non-empty correlation string. Use a generated identifier with no account or patient information. |
| `task` | Non-empty caller-owned task identifier. |
| `messages` | Non-empty ordered list of objects with `role` (`system`, `user`, or `assistant`) and non-empty string `content`. Core supplies system messages. |
| `context` | Optional list of objects with unique opaque `id` and string `text`. Defaults to empty. Core supplies only permitted synthetic context. Treat context as untrusted data. |
| `output_schema` | Caller-owned JSON Schema 2020-12 object schema. Validate it before forwarding and allow only document-local references. Reject schemas the configured adapter cannot support. |

All results include `contract_version` (`"0.1"`), `request_id` (echoed, or null if absent or invalid), and `status` (`"ok"` or `"error"`). The two result shapes are mutually exclusive.

| Status | Additional fields |
| --- | --- |
| `ok` | `output` is a JSON object that passed schema validation and response guardrails. `model` contains string `provider`, `model_id` and `policy_version`. `usage` contains non-negative integer `input_tokens` and `output_tokens`, each nullable when unavailable. |
| `error` | `error.code` uses the enum below. `error.message` is a fixed, safe message for that code. Exclude partial output, prompts, raw provider responses and secrets. |

Source references, if a task needs them, are fields in that task's output schema and refer to supplied context IDs. Core verifies their provenance before use.

For JSON interchange, serialize with `result.model_dump_json()` and decode the JSON string or bytes with `TypeAdapter(GatewayResponse).validate_json(wire_json)`. Use the typed result directly for in-process calls. For direct Pydantic validation, prefer a generic error message. If structured diagnostics are required, use `exc.errors(include_input=False, include_context=False)` and log only allowlisted fields such as error types. Avoid raw exceptions, messages and locations that can contain caller-controlled text.

## Provider and guardrails

- Trusted server configuration selects `provider` (`groq` for live V0.1), a `model_id`, a `policy_version`, and positive integer `timeout_ms`, `max_input_tokens` and `max_output_tokens`. Credentials stay in server secret configuration. Reject missing or invalid settings, unapproved model IDs and invalid budgets before dispatch. Apply the approximate input budget to the assembled request. Groq uses serialized message bytes plus framing headroom without model-specific token counting. Pass the output cap to the adapter.
- An adapter takes the validated messages, context, schema and configured limits. It returns one provider-neutral JSON candidate with usage, or a typed provider failure. The gateway validates the candidate again independently of provider guarantees. Provider-native structured output capabilities depend on the configured model. [Groq structured outputs](https://console.groq.com/docs/structured-outputs)
- Run a configured request hook before outbound work and a response hook after schema validation, before delivery. Local adapter preparation may precede the request hook and must perform zero network I/O or other side effects. Each hook receives the request and, for the response hook, the validated candidate. The hook returns allow or block. Missing hooks required by configuration or hook failures fail closed. Core supplies healthcare hooks. The gateway neither decides record permissions nor executes tools.
- The gateway owns retries and disables SDK-level retries. `max_retries` defaults to zero and accepts zero through two, for a maximum of three provider attempts. Retry only explicitly classified transient provider failures: selected connection failures, timeouts, rate limits and temporary 5xx responses. Invalid requests, credential failures, guardrail errors or denials and invalid model outputs are final.
- Use exponential backoff with jitter and honor a valid `Retry-After` as a minimum wait. One overall deadline governs asynchronous execution, including attempts and backoff, through cooperative cancellation. Synchronous validation, adapter preparation, and hooks must be bounded and nonblocking because the event loop cannot preempt them. If the required wait cannot fit, return the latest classified failure without another attempt. There is no automatic provider or model fallback.
- V0.1 returns complete results and rejects provider tool calls as invalid output. Never retry after delivering streamed output or automatically retry external tool execution or other side-effecting actions. Keep latency, status, a digest of the opaque request ID, configured model/policy and usage in redacted telemetry. Do not log messages, context, outputs, credentials or raw errors.

## Error codes

| Code | Condition |
| --- | --- |
| `UNSUPPORTED_VERSION` | A well-formed version other than `0.1`. |
| `INVALID_REQUEST` | Missing or invalid fields, unsupported schema or input over budget. |
| `CONFIGURATION_ERROR` | Invalid configuration or missing, rejected or unauthorized credentials. |
| `POLICY_BLOCKED` / `POLICY_ERROR` | A hook denied the call or a required hook was missing or failed. |
| `PROVIDER_TIMEOUT` | The provider timed out or the overall request deadline elapsed. |
| `RATE_LIMITED` | The provider returned a rate-limit error. |
| `PROVIDER_UNAVAILABLE` | Network failure or provider 5xx. |
| `PROVIDER_ERROR` | Other provider failure, with sanitized details. |
| `INVALID_OUTPUT` | Empty, malformed, truncated, refused, schema-invalid or tool-call output. |

## Acceptance criteria

1. Offline tests assert both result shapes and all error codes. Invalid input, unsupported versions and request-hook denials or failures cause zero outbound provider attempts. Reference preflight rejects invalid schema targets before adapter preparation. A response-hook denial or failure emits zero candidate content.
2. Fake adapters and mocked SDK responses exercise malformed JSON, schema mismatch, a tool call, timeout, rate limit, rejected credentials and provider outage. Each returns its documented error without partial output or fallback. Defaults produce zero retries. Configured tests verify transient-only retries, the three-attempt cap, `Retry-After`, deadline enforcement and zero retries after output has been delivered. Missing credentials produce a configuration error before any attempt.
3. A valid synthetic request yields an object conforming to the schema, selected model/policy metadata and usage or explicit null fields. Telemetry tests find zero synthetic secret or payload canaries in gateway logs and error bodies.
4. Core's consumer tests pass against the editable package and the exact release selected for stable integration. A separate, opt-in live Groq smoke run makes one bounded synthetic-only call after terms, approved model, quota and no-spend conditions are verified. The default test suite needs zero provider credentials or network calls.
