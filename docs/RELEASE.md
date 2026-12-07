# Gateway V0.1 release preparation

Apache-2.0 is the approved project license. The root [LICENSE](../LICENSE) is included in the source distribution and wheel, and the wheel declares `License-Expression: Apache-2.0`. Source hosting can proceed after initial commit approval. The official package release has separate gates below. [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)

## Verification dependency snapshot

These are the resolved versions in the Windows Python 3.13.17 verification environment. The snapshot records the tested environment. Release resolution for other platforms or Python versions still needs verification.

| Group | Versions |
| --- | --- |
| Direct runtime | groq 1.7.0, httpx 0.29.0, jsonschema 4.26.0, pydantic 2.14.4, referencing 0.37.0 |
| Resolved runtime dependencies | annotated-types 0.8.0, anyio 4.16.0, attrs 26.1.0, certifi 2026.11.20, distro 1.9.0, h11 0.16.0, httpcore 1.0.9, idna 3.21, jsonschema-specifications 2025.9.1, pydantic-core 2.50.5, rpds-py 2026.9.1, sniffio 1.3.1, typing-extensions 4.16.0, typing-inspection 0.4.5 |
| Build and verification | setuptools 84.2.1, wheel 0.48.0, pip 26.2.2, pytest 9.2.0, Ruff 0.17.6, colorama 0.4.6, iniconfig 2.3.1, packaging 26.4, pluggy 1.7.0, Pygments 2.21.0 |

## Dependency distribution review

- Installed metadata reports Apache-2.0 for Groq and distro, BSD-3-Clause for HTTPX, httpcore, and idna, and MIT for the remaining runtime packages except Certifi and typing-extensions. Certifi declares MPL-2.0 and typing-extensions declares PSF-2.0.
- The gateway wheel and source distribution contain the project's own files and dependency metadata. Dependencies are installed separately and no third-party code is bundled in these artifacts.
- If a future artifact bundles dependencies, preserve applicable copyright notices and license texts. For Apache-licensed components, carry forward applicable NOTICE material and mark modified files. For MPL-covered files distributed in executable form, make their matching source available under the MPL and tell recipients how to obtain it. Review the resolved packages and their notices for each bundled artifact. This includes build and test tools if distributed. [Apache redistribution terms](https://www.apache.org/licenses/LICENSE-2.0) · [MPL distribution requirements](https://www.mozilla.org/en-US/MPL/2.0/#responsibilities)
- The Groq SDK license covers the client library. Hosted-service terms and access approvals are separate.

## Official package release checklist

- [x] Verify schema preflight, consumer response decoding, and sanitized errors offline.
- [x] Finalize Apache-2.0 and verify license inclusion and SPDX metadata in the build.
- [x] Install a fresh wheel in an isolated Python 3.13 environment. Run offline tests and check metadata and secret exclusions.
- [ ] Confirm green GitHub Actions runs on Python 3.11 and 3.13.
- [ ] Approve the release channel and verify the exact distribution artifacts and their dependency notices.
- [ ] Run Core consumer tests against the exact release wheel before pinning it.
- [ ] Obtain approval before publishing or tagging.
