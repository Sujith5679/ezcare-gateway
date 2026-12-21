# Gateway architecture after Phase B

Keep this repository domain-neutral and independently versioned. Contract 0.1 is unchanged; Core continues to own healthcare policy, authorization and action execution.

- `gateway.py`: bounded provider invocation/retries and redacted completion telemetry.
- `validation.py`: request version/schema checks, output construction/schema validation and policy-hook execution.
- `provider.py`: replaceable provider protocol and typed outcomes; no automatic fallback.
- `groq_provider.py`: fixed SDK lifecycle/I/O and safe provider failure classification. SDK retries remain disabled.
- `groq_payload.py`: local prompt/context assembly and completion parsing; context remains untrusted.
- `models.py`, `schemas.py`, `config.py`, `errors.py`: existing public/schema/config/error boundaries.
- `scripts/smoke_groq.py`, `tests/`, dependency pins and release documents remain preserved.

Existing public imports, cooperative deadlines, model allowlists, budget checks, no output streaming, guardrails and secret-safe telemetry are unchanged. Eighty-nine offline checks and Core consumer checks passed. No actual Groq call, package release, dependency/version change, new provider, model runtime, commit or push. Existing wheel/hosted-CI/release approvals remain separate. See Core's [Phase B verification](../../ezcare%20core/docs/PHASE_B.md) and [canonical roadmap](../../ezcare%20core/docs/ROADMAP.md). Phase C actual Groq integration is not started.
