# EzCare gateway instructions

- Maintain a reusable, domain-neutral Python package. Own the model adapter interface, request/result validation, prompt and policy extension contracts, budgets, typed failures and redacted observability.
- Keep healthcare policy, patient context authorization and action execution in core. Accept only context supplied under the caller's permissions. Treat model tool proposals as data for the caller's authorized executor.
- Bound retries and timeouts, use approved providers, avoid silent fallback and exclude sensitive payloads and secrets from telemetry. Use synthetic data in tests and smoke runs.
- Version the public contract. Verify compatibility and release it before core updates its pin. Model endpoints integrate through adapters with contract and regression checks.
- In the shared workspace, refer to the sibling Core repository's PRD, SDD, roadmap, and constitution in its `docs/` directory. The constitutional reference is v1.1.0, ratified 2026-12-07 and pinned by checksum in the workspace-level `AGENTS.md`.
- Follow [PLAN.md](PLAN.md) and record verification and decisions in [STATUS.md](STATUS.md). Implementation requires owner approval.
