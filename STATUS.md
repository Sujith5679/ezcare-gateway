# Gateway status

## Chat and privacy candidate 0.2.0rc2

The local candidate adds deterministic identifier detection and an outbound authorization callback for every cloud attempt and its result. Private routes stay on loopback. Gateway passed 122 tests and Ruff. Two matching wheel builds and the source distribution were checked against the 16 source modules, Apache-2.0 license and package version. EzCare Simple starts with this wheel in a separate virtual environment. Hosted release review remains pending. [Chat contract](docs/CHAT_CONTRACT.md)

## Chat candidate 0.2.0rc1

The local wheel adds chat routing, capability checks, healthcare guardrails, bounded native proposals, rate and concurrency limits, circuits, availability checks and safe streaming. The original structured paths passed their existing regressions. The package suite passed 107 tests, including cancellation, private routing, invalid tool and schema outputs, deadlines and HTTP rate limiting. The independent candidate wheel is bundled in EzCare Simple for owner review. [Chat contract](docs/CHAT_CONTRACT.md)

## Pre-training local model check

Ollama 0.40.26 and MedGemma 2 e4b completed six Windows CPU requests through the
existing Gateway contract. Five matched the expected fictional evidence outcome.
The missing-evidence case failed abstention. GPT-OSS 20B completed the same
six cases and returned one extra citation. The provider default remains
unchanged. Seven focused Ollama adapter tests passed.

[Measurement and application evidence](../ezcare%20core/docs/PRETRAINING_ENGINEERING.md)

## Local Ollama adapter

Gateway contract 0.1 now accepts a loopback Ollama provider. The adapter bounds
and buffers native NDJSON, validates complete structured output, rejects
remote/cloud models and tool calls, and exposes only response and usage
metadata. The existing Groq adapter and public contract are compatible. The
offline gateway suite passed 98 checks. MedGemma 2 runtime fit and output
quality await a separately reviewed local model install and evaluation.

## Phase F — unchanged contract evaluated

All 91 checks pass on unchanged code at
`2b909dd4770042a90118054a1908a1ede1f1d14b`. Core's new bounded permit exercised
actual free-only 20B/120B availability/routing and source-guarded explanation.
Default model unchanged; no new adapter, release, dependency pin, training,
commit or push. Core records failed/unavailable paths explicitly in
[Phase F](../ezcare%20core/docs/PHASE_F.md). Documentation changes only here.

## Phase D integration - 2026-12-18

Core reuses contract 0.1 for closed-source-pointer educational claims, a separate support check, literal intake and fictional drafts. Its new authorization/counters/source-sharing hooks stay in Core; existing provider validation, reasoning suppression, cancellation and no-retry behavior remain. Gateway code/pins and the accepted uncommitted Phase B/C work are preserved. No new provider/model, package release, training, commit or push. [Actual setup/results and boundaries](../ezcare%20core/docs/PHASE_D.md). Earlier entries are historical.

## Phase C adapter implemented - 2026-12-18

Preserved Phase B changes and contract 0.1. Added opt-in strict schema wire requests, GPT-OSS reasoning suppression/low effort, exact response-model validation and metadata-only model catalogue access with diagnostic suppression. All 91 Gateway checks passed, including schema transport/local-constraint checks; Core consumer/frontend and ten isolated PostgreSQL checks passed. Core completed its owner-approved 24-request 20B live demonstration (18 responses, six integration errors; permit consumed), without 120B inference, and records genuine results in [PHASE_C.md](../ezcare%20core/docs/PHASE_C.md). No 120B inference, paid fallback, new dependency/pin, package release, training, commit or push. Prior entries are historical.

## Phase B cleanup verified - 2026-12-18

Contract 0.1/provider protocol and Core dependency pin remain unchanged. Separated request/output/policy validation and Groq payload parsing from bounded execution/SDK lifecycle. Removed confirmed unused imports/constant. 89 existing offline checks passed (83 execution/provider plus six mocked smoke checks), and Core consumer checks passed. Ruff/compilation/whitespace passed. No live Groq call or package release; existing wheel/hosted-CI/release gates remain open. [Final structure](docs/ARCHITECTURE.md) - [Core verification](../ezcare%20core/docs/PHASE_B.md). Stop after Phase B; Phase C, new provider/model, dependency change, commit and push are not started.

Earlier entries are historical.


- **Implemented** — Contract 0.1 schemas, provider protocol, fixed Groq SDK adapter, caller guardrails, local output validation, typed failures and redacted telemetry. Gateway-managed retries default to zero and are capped at two. SDK retries are disabled. [Contract 0.1](docs/CONTRACT.md)
- **Verified** — On Python 3.13.17, 89 offline tests passed from both the developer environment and an isolated wheel install. Ruff lint, format and `pip check` passed. Python 3.11 was unavailable. Wheel metadata and secret exclusions were verified. [Implementation and verification notes](docs/IMPLEMENTATION.md)
- **Remediated** — Schema preflight rejects invalid referenced targets before adapter preparation. Consumer JSON decoding and error redaction have regression coverage. The contract defines cooperative deadlines, approximate input budgets, and zero outbound attempts on request-hook rejection. [Contract review](docs/IMPLEMENTATION.md#contract-review)
- **Initial repository ready for approval** — Apache-2.0 is finalized in LICENSE and package metadata. CI is configured for credential-free wheel installation, offline tests, and Ruff on Python 3.11 and 3.13. Hosted CI results await the first push.
- **Official package release blocked** — Require green Python 3.11 and 3.13 CI runs, Core consumer tests against the exact release wheel, distribution review, and separate release approval. [Release checklist](docs/RELEASE.md)
- **Latest live smoke passed** — The corrected script made one synthetic request to `openai/gpt-oss-20b` and received HTTP 200. The gateway returned `{"answer":"hello"}` in 372.61 ms with 142 input and 64 output tokens. The request guardrail ran before dispatch and the response guardrail accepted the schema-validated result. [Live verification record](docs/IMPLEMENTATION.md#live-smoke-verification)
- **Smoke script review** — The local key was enclosed in quotes, which the previous manual script passed to the SDK as literal characters. The [new script](scripts/smoke_groq.py) strips matching quotes, uses the configured model, and defaults to a local check. That check passed against the local `.env` with zero provider attempts. Mocked tests verified the credential header and retry limit. A provider request requires explicit `--live` use and approval. Core consumer compatibility and an exact released pin remain separate integration work.
