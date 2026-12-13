# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.10.x` (source previews) | Yes |
| `0.9.x` | Yes |
| `< 0.9.0` | No |

## Scope Boundaries

`android-delivery-workflows` provides offline AAB preflight verification (`tools/aab-preflight/preflight.py` using `bundletool` and JDK), reusable GitHub Actions workflow examples, an offline routing Agent Skill (`skills/android-delivery`), and local diagnostic/preview demos (WebRTC, BLE, ADB upgrade, and emulator runtime smoke probes).

- **Offline & CI preflight scope**: `preflight.py` inspects signed `.aab` bundles and JSON release contracts locally or in CI without modifying candidate bundles or uploading artifacts to app stores.
- **Caller-invoked build & runtime demos**: Gradle builds, ADB commands, and emulator CI workflows execute only when explicitly invoked by the caller and should only be run against trusted projects and controlled test environments.

## Reporting a Vulnerability

If you discover a security issue (for example, upload signature or certificate fingerprint check bypass in AAB preflight, command or workflow injection in wrapper scripts or reusable GitHub Actions, path traversal in report output paths, or unsafe handling of crafted manifests or release contracts), please report it privately via GitHub Security Advisories on `LeeJUNhao791/android-delivery-workflows` rather than opening a public issue.

**Do not attach** private signing keystores, signing passwords or CI secrets, proprietary vendor AARs or AABs, or unredacted local host paths.

Please include:
- A minimal synthetic reproduction case (for example, a test-signed demo AAB or redacted `release.json`).
- The Python, JDK, and `bundletool` versions (or workflow ref) and exact command or inputs used.
- Observed behavior vs. expected behavior.
