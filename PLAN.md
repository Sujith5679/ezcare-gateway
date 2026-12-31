# Gateway V0.1 plan

## Chat and standalone EzCare integration

Extend the existing Groq and Ollama adapters for chat, structured completions, native tool proposals and private vision input. Run both the contract 0.1 regressions and the new chat policy cases. Build and verify a local candidate wheel for the standalone launcher. The official distribution and hosted CI remain separate release steps. [Chat contract](docs/CHAT_CONTRACT.md)

## Configurable local inference

Add the local Ollama chat adapter under the existing provider protocol.
Keep contract 0.1, local structured validation, redacted usage, bounded
response size and cancellation. Verify wire compatibility without requiring a
model download. Core owns provider selection, evidence and consent.

## Phase F — consumer evaluation

Contract 0.1 and Gateway revision `2b909dd4770042a90118054a1908a1ede1f1d14b`
are retained. All 91 baseline checks passed. Core executed separately approved
free-only 20B/120B routing probes and source-grounded explanation; 20B remains
default. No adapter, dependency/pin, retry/fallback, model authority, training,
commit or push. [Actual results and limits](../ezcare%20core/docs/PHASE_F.md).

## Phase D integration - 2026-12-18

Core reuses contract 0.1 for closed-source-pointer educational claims, a separate support check, literal intake and fictional drafts. Its new authorization/counters/source-sharing hooks stay in Core; existing provider validation, reasoning suppression, cancellation and no-retry behavior remain. Gateway code/pins and the accepted uncommitted Phase B/C work are preserved. No new provider/model, package release, training, commit or push. [Actual setup/results and boundaries](../ezcare%20core/docs/PHASE_D.md). Earlier entries are historical.

## Phase C - owner-authorized live integration, 2026-12-18

Retain public contract 0.1 and the existing Phase B refactor. Add opt-in strict JSON schema transport, exact response-model checks, GPT-OSS reasoning suppression and bounded model catalogue metadata access. Core owns synthetic execution permits, source rights, budgets, consent and all clinical/action decisions. No SDK retry, paid fallback, package/version/pin change or model switch. Verify mocked wire compatibility and existing suite; actual synthetic execution is bounded by Core docs/phase-c-live-001.json.

## Phase B - owner-authorized cleanup, 2026-12-18

Preserve contract 0.1 and provider protocol; split output/policy validation and Groq payload parsing from execution. Keep bounded retries, safe telemetry and disabled live execution. Verify the existing offline gateway suite and Core consumer checks. No dependency/version/pin change, new provider, live call, commit or push.


The [gateway 0.1 contract](docs/CONTRACT.md) includes the approved gateway-managed retry policy. See [STATUS.md](STATUS.md) for verification and remaining gates.

| Order | Work | Acceptance criteria |
| --- | --- | --- |
| 1 | **Implemented.** Pydantic contract, local schema checks, provider protocol, guardrails and safe error results. | Offline tests exercise both response shapes, invalid requests, all error codes, hook failures and telemetry canaries. |
| 2 | **Implemented.** Groq SDK adapter with SDK retries disabled and a gateway retry limit of 0–2. | Mock HTTP tests exercise classification, attempt limits, `Retry-After`, cooperative deadlines and safe logging. |
| 3 | **Verified locally.** Editable installation, wheel build and wheel installation succeeded. | The gateway suite passed from both installations. Core consumer checks and an exact released pin follow separately. |
| 4 | **Live verification passed.** The approved run returned HTTP 200 and `{"answer":"hello"}` in one attempt. | The schema and both guardrails passed. [Live verification record](docs/IMPLEMENTATION.md#live-smoke-verification) |
| 5 | **Initial repository preparation complete.** | Apache-2.0 license and metadata, credential-free CI, offline package checks, and Git-eligible file review are ready for initial commit approval. |

The official package release remains blocked on Python 3.11 and 3.13 CI results, Core consumer tests against the exact wheel, and release approval. See the [release checklist](docs/RELEASE.md).

## Phase B outcome

Contract 0.1/provider protocol and Core dependency pin remain unchanged. Separated request/output/policy validation and Groq payload parsing from bounded execution/SDK lifecycle. Removed confirmed unused imports/constant. 89 existing offline checks passed (83 execution/provider plus six mocked smoke checks), and Core consumer checks passed. Ruff/compilation/whitespace passed. No live Groq call or package release; existing wheel/hosted-CI/release gates remain open. [Final structure](docs/ARCHITECTURE.md) - [Core verification](../ezcare%20core/docs/PHASE_B.md). Stop after Phase B; Phase C, new provider/model, dependency change, commit and push are not started.
