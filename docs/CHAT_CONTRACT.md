# Gateway chat contract 0.2 candidate

In `0.2.0rc2`, the optional per-request `authorize` hook rechecks application egress permission before each Groq attempt and after its response. A rejected check ends dispatch, including retries. The healthcare profile uses local identifier recognition and private-context detection on public history and tool arguments. Local masking is a separate operation and keeps the original privacy classification.

The `ezcare-gateway` distribution now supports `ChatGateway` alongside the existing [structured contract 0.1](CONTRACT.md). The application supplies messages and authorization context and continues to own tools, sources, record access and clinical decisions. The base gateway accepts generic policies. `ezcare_gateway.healthcare` provides the opt-in healthcare profile used by EzCare.

| Type or method | Contract |
| --- | --- |
| `ChatRequest` | Task, opaque actor bucket, privacy classification, ordered messages, optional response schema or exposed tool definitions, and optional output cap. Privacy defaults to private. A caller-supplied follow-up hint represents an already authorized conversation topic. |
| `ChatModel`, `TaskRoute` | Registered model IDs, provider, text/schema/tools/vision capabilities, input and output budgets, ordered aliases, deadline and retry limit. Private task registrations only accept loopback Ollama. |
| `ChatGateway.invoke` | Returns a validated assistant message, actual provider and model, and reported usage. Proposals must match an exposed tool and its schema. Call IDs are checked and JSON is parsed locally. The caller still verifies execution permissions and typed values. |
| `ChatGateway.stream` | Emits provider activity followed by the complete validated reply. Closing the iterator cancels work and closes transport. Ollama NDJSON is buffered under a wire cap. Groq responses are read with a bounded HTTP response body. |
| `ChatGateway.snapshot`, `health` | Returns process-local circuit and concurrency state, plus optional authenticated provider catalogue checks. Health returns only registered model IDs found in the provider catalogue. The application owns probe authorization. |

## Failure and privacy behavior

The request policy runs before network access. Credentials, record values, prompts and model text are excluded from telemetry. Logs include provider, allowlisted model ID, safe outcome code, latency and reported token counts. Input estimates account for serialized text and framing. Images require private routing and have a separate wire bound. A provider returning out-of-budget output, unfinished output, or unsupported proposals yields a typed failure.

Limits cover per-actor request admission, per-provider attempts and concurrent requests. The circuit uses a cooldown and a single probe after consecutive transient failures. Bounded retries honor the remaining deadline and default to zero. Approved public requests can fall back to a configured local model for an eligible failure. A private request never uses Groq. Rate and circuit state are per process and reset on restart. The package performs no metering of account billing or clinical validation.

The healthcare profile performs conservative input-scope, instruction-override, identifier and output-safety checks. It complements the application’s deterministic emergencies, current consent checks, evidence grounding and exact-version clinician approvals. Its patterns are deliberately bounded.
