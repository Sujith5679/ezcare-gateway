# Gateway V0.1 plan

The [gateway 0.1 contract](docs/CONTRACT.md) includes the approved gateway-managed retry policy. See [STATUS.md](STATUS.md) for verification and remaining gates.

| Order | Work | Acceptance criteria |
| --- | --- | --- |
| 1 | **Implemented.** Pydantic contract, local schema checks, provider protocol, guardrails and safe error results. | Offline tests exercise both response shapes, invalid requests, all error codes, hook failures and telemetry canaries. |
| 2 | **Implemented.** Groq SDK adapter with SDK retries disabled and a gateway retry limit of 0–2. | Mock HTTP tests exercise classification, attempt limits, `Retry-After`, cooperative deadlines and safe logging. |
| 3 | **Verified locally.** Editable installation, wheel build and wheel installation succeeded. | The gateway suite passed from both installations. Core consumer checks and an exact released pin follow separately. |
| 4 | **Live verification passed.** The approved run returned HTTP 200 and `{"answer":"hello"}` in one attempt. | The schema and both guardrails passed. [Live verification record](docs/IMPLEMENTATION.md#live-smoke-verification) |
| 5 | **Initial repository preparation complete.** | Apache-2.0 license and metadata, credential-free CI, offline package checks, and Git-eligible file review are ready for initial commit approval. |

The official package release remains blocked on Python 3.11 and 3.13 CI results, Core consumer tests against the exact wheel, and release approval. See the [release checklist](docs/RELEASE.md).
