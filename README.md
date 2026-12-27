# Android Delivery Workflows

[简体中文](README.zh-CN.md) · [Quick start](docs/getting-started.md) · [WebRTC on Android](docs/webrtc-native.md) · [Live camera test](docs/webrtc-preview.md#run-with-a-desktop-camera) · [Latest release](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/latest)

[![Android delivery CI on main](https://github.com/LeeJUNhao791/android-delivery-workflows/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/LeeJUNhao791/android-delivery-workflows/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/LeeJUNhao791/android-delivery-workflows)](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/latest)
[![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Check a signed Android App Bundle before upload, or verify how a Kotlin or Flutter app plays and recovers a WebRTC stream. The WebRTC guide includes Pixel 4 XL results.

[Offline probe transcript](docs/assets/delivery-demo-transcript.txt) · [Renderer script](examples/render_offline_demo.py) — *15-second terminal GIF rendered from local pure-Python CLI probes (`upgrade.py diagnose` on the bundled downgrade log, `preflight.py` invalid-contract exit `2`, `check_splits.py` on a simulated `.apks` ZIP with a stub checker, and 102 pure-Python offline unit tests). No device, emulator, JDK, `bundletool`, or bash metadata tests ran in this GIF.*

![Android Delivery Workflows 15-second offline Python probe demo](docs/assets/delivery-demo.gif)

![Actual AAB preflight: six checks pass; the same signed demo is rejected for a duplicate version](docs/assets/delivery-demo.png)

Actual output visualization captured on 2026-11-26 from a compiled, test-signed PageProbe diagnostic demo. Offline AAB preflight only; device execution and store upload are separate. [Reproduction commands, input hash, and scope](docs/assets/demo.md).

| Check | What the report shows |
| --- | --- |
| Bundle structure and app identity | Package name, `versionCode`, and `versionName` |
| Upload signature | Signed content and the actual SHA-256 fingerprint of the signing certificate |
| Version progression | Whether `versionCode` exceeds the previous version you provide |
| Candidate identity | The AAB's SHA-256 and the source commit when supplied |

## Quick start

For agent-assisted offline handoff, use the self-contained [Android delivery skill](skills/android-delivery/SKILL.md). It routes SDK comparison, APK/AAB checks and explicitly requested MOCK runs to separately acquired tool checkouts, preserving each check's evidence and exit status. Copying the skill does not install those tools or enable device execution.

Bring a signed `.aab`, Python 3.11+, JDK 17, and the [bundletool 1.18.1 standalone JAR](https://github.com/google/bundletool/releases/tag/1.18.1). Copy the [release contract template](tools/aab-preflight/release.example.json) to `release.json` and enter the expected values.

```sh
python tools/aab-preflight/preflight.py candidate.aab --expect release.json --bundletool path/to/bundletool-all-1.18.1.jar
```

Open `build/preflight/report.md` for the review and `build/preflight/report.json` for automation. Exit codes are `0` for pass, `1` for rejected bundles, and `2` for input or setup errors. The preflight runs offline and covers the checks shown above. Store upload and review happen separately.

[Build the Kotlin demo, reproduce a duplicate version, or add the workflow to your repository](docs/getting-started.md).

## APK 16 KB Action example

The [cross-repository consumer](examples/apk-16kb-action/README.md) invokes Android SDK Toolkit by a fixed commit SHA on Ubuntu and Windows. Synthetic inputs verify pass, alignment failure, invalid input, and not-applicable outcomes, with single, multiple and unknown candidate AAR matches in the Actions summary and JSON reports.

## 16 KB runtime evidence

For installation, launch and one selected JNI event on a 16 KB emulator, use the [runtime evidence protocol and reusable CI](docs/android-16kb-runtime.md). For the fixed Luanti Settings/Back UI smoke probe on the same 16 KB emulator, see the [Luanti UI smoke guide](docs/luanti-ui-smoke.md) (retained screenshots require manual visual review). Both results are separate from static checks and physical-device acceptance.

## BLE counter example

The Kotlin app scans for a Windows BLE counter, reads its value, subscribes to updates, and retries after a disconnect. Follow the [BLE guide](docs/ble-recovery.md) and see the [hardware test record](docs/ble-evidence.md). The Pixel 4 XL restored its subscription and received a fresh notification in 11.643 seconds. Kalama's initial connection failed with GATT status 133.

## ADB upgrade and install diagnosis

Build two versions of a dedicated demo and check whether a local record survives an in-place APK upgrade. On Kalama (Android 15), the record survived the upgrade from version 1 to 2 and Android rejected the attempted downgrade. [ADB upgrade guide](docs/adb-upgrade.md)

## WebRTC preview check

Run a fixed video stream under normal, rate-limited, and interrupted UDP forwarding. The report records first-frame time, receiver stats, and recovery time. [WebRTC preview guide](docs/webrtc-preview.md)

## Native preview and Flutter bridge

Run the same WebRTC scenarios on the Kotlin debug receiver and launch it from a Flutter platform channel. [Native preview guide](docs/webrtc-native.md)

Related projects include [Android SDK Toolkit](https://github.com/LeeJUNhao791/android-sdk-toolkit) for SDK/JNI delivery, [AI App Regression](https://github.com/LeeJUNhao791/ai-app-regression) for cross-platform regression, and [GLB Dimension Check](https://github.com/LeeJUNhao791/glb-dimension-check) for static 3D assets.

[Contributing](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Security](SECURITY.md) · [MIT License](LICENSE)
