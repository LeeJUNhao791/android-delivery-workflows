# Changelog

Dates are GitHub Release publication dates in UTC.

## Unreleased

## [v0.10.0](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.10.0) - 2026-12-27

- Promote the `v0.10.0-preview.1` and `v0.10.0-preview.2` 16 KB x86_64 emulator runtime evidence protocol (`tools/16kb-runtime/runtime.py`, `.github/workflows/android-16kb-runtime.yml`), pinned Hello JNI Callback and Luanti 5.18.1 selected-JNI callers, GBK-safe CLI JSON Unicode escaping, and the fixed Luanti Settings/Back UI smoke probe (`tools/16kb-runtime/luanti_ui_smoke.py`, `.github/workflows/luanti-ui-smoke.yml`, `docs/luanti-ui-smoke.md`) to stable `v0.10.0`. Runtime and UI smoke evidence remain separate from static checks and ARM physical-device acceptance, and UI smoke output remains `pending_visual` (`ui_smoke_passed=false`) pending manual visual review.
- Add a 15-second offline Python probe terminal demo GIF, sanitized transcript, and local renderer (`docs/assets/delivery-demo.gif`, `docs/assets/delivery-demo-transcript.txt`, `examples/render_offline_demo.py`) covering `upgrade.py diagnose`, `preflight.py` invalid-contract rejection, simulated `check_splits.py` stub cases, and 102 pure-Python offline unit tests (offline-only; excludes device/emulator execution, JDK/`bundletool` AAB tests, and bash metadata tests). Use dynamic host-username sanitization in `examples/render_offline_demo.py`.
- Add repository security policy (`SECURITY.md`), community conduct guidelines (`CODE_OF_CONDUCT.md`, [#21](https://github.com/LeeJUNhao791/android-delivery-workflows/pull/21)), and align bilingual README release badges and links to the latest stable release.

## [v0.10.0-preview.2](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.10.0-preview.2) - 2026-12-12

- Add a fixed Luanti 5.18.1 Settings/Back UI smoke probe (`tools/16kb-runtime/luanti_ui_smoke.py`, `tools/16kb-runtime/tests/test_luanti_ui_smoke.py`, `.github/workflows/luanti-ui-smoke.yml`, and `docs/luanti-ui-smoke.md`) on the API 35 `google_apis_ps16k` x86_64 emulator. Records a minimum 120-second guest boot-age preparation stage, verified segmented JNI/post-JNI logs, PID history, optional fixed Android fullscreen-tutorial confirmation, and scheduled plus Settings/Back screenshots with SHA-256 manifests. Machine output remains `pending_visual` (`ui_smoke_passed=false`); actual rendered scenes require manual visual review, and ARM hardware or gameplay require separate verification. [#19](https://github.com/LeeJUNhao791/android-delivery-workflows/pull/19)
- Link `docs/luanti-ui-smoke.md` under the 16 KB runtime evidence sections in `README.md` and `README.zh-CN.md`.

## [v0.10.0-preview.1](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.10.0-preview.1) - 2026-12-10

- Add a collector, an offline verifier and a reusable workflow for observing one source-mapped JNI event on an x86_64 emulator with 16 KB pages. The workflow checks the installed APK hash and ties the event to a fresh app process. The official Hello JNI Callback caller exercises the native ticker callback. [#17](https://github.com/LeeJUNhao791/android-delivery-workflows/pull/17)
- Add a caller for the official Luanti 5.18.1 x86_64 APK. Its selected event marks entry to SDL’s native `nativeRunMain()` function. Gameplay, rendering, other native libraries and ARM hardware require separate verification. [#18](https://github.com/LeeJUNhao791/android-delivery-workflows/pull/18)
- Escape Unicode in CLI JSON output so GBK consoles can print reports containing characters such as emoji. Parsed JSON values and UTF-8 report and log files are preserved. [#18](https://github.com/LeeJUNhao791/android-delivery-workflows/pull/18)

## [v0.9.0](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.9.0) - 2026-12-03

- Add the self-contained offline `skills/android-delivery/` orchestration skill (`SKILL.md`, `references/tool-map.md`, `references/handoff.md`, `evals/evals.json`) and link it from `README.md` and `README.zh-CN.md`. Routes `aar-diff`, `apk-page-size-check`, AAB preflight, and `droid-chaos` (`scaffold`, `validate`, and explicitly requested `--mock-fixture` runs) to separately acquired tool checkouts while preserving exit codes, failure boundaries, and offline-only scope; copying the skill does not install external tools or enable real-device execution. [#16](https://github.com/LeeJUNhao791/android-delivery-workflows/pull/16)
- Run isolated synthetic AAB 16 KiB (`PASS`) and 4 KiB (`FAIL` on ZIP offset `4096`) alignment controls from each CI build's `demo-candidate` artifact via `.github/workflows/aab-alignment-hosted-proof.yml` (called by the `alignment-controls` job in `.github/workflows/ci.yml`) and `tools/aab-preflight/tests/build-hosted-controls.py`, using the synthetic ARM64 ELF fixture from `android-sdk-toolkit` (`dbd640e7b4ccd8a87beb8ca1ed21be3b301b979c`) with demo `base/lib/` and `base/native.pb` excluded. Covers synthetic CI alignment checks only, not real-device 16 KiB proof. [#15](https://github.com/LeeJUNhao791/android-delivery-workflows/pull/15)
- Add `CHANGELOG.md` documenting releases from `v0.1.0` through `v0.8.1` and `Unreleased` updates. [#14](https://github.com/LeeJUNhao791/android-delivery-workflows/pull/14)
- Show actual signed AAB preflight outcomes in both READMEs, with reproduction commands, input hash, and scope (`docs/assets/delivery-demo.png`, `docs/assets/demo.md`). The captured PageProbe example covers offline preflight only; split generation, device execution, and store upload require separate verification. [#13](https://github.com/LeeJUNhao791/android-delivery-workflows/pull/13)

## [v0.8.1](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.8.1) - 2026-11-25

- Update English and Chinese AAB examples to call the reusable preflight workflow at v0.8.0, including the optional ARM64 split alignment check.
- Document preflight of a signed MediaPipe debug AAB and its static ELF and ZIP alignment reports for splits generated for a synthetic ARM64 target.
- Use Android SDK Toolkit v0.9.0 for the WebRTC APK alignment checks and the intentionally unaligned ZIP control in CI.

## Earlier releases

- [v0.8.0](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.8.0)
- [v0.7.1](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.7.1)
- [v0.7.0](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.7.0)
- [v0.6.0](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.6.0)
- [v0.5.1](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.5.1)
- [v0.5.0](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.5.0)
- [v0.4.0](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.4.0)
- [v0.3.0](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.3.0)
- [v0.2.0](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.2.0)
- [v0.1.0](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/tag/v0.1.0)
