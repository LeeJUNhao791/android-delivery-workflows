# Selected JNI runtime evidence on a 16 KB emulator

This protocol installs one base APK, verifies the installed package's APK hash,
launches an explicit activity and observes a caller-selected JNI log event in
that app process. It requires an **observed** `getconf PAGE_SIZE` of `16384`.
The [Android testing guide](https://developer.android.com/guide/practices/page-sizes#test)
describes the experimental 16 KB emulator images and the page-size check.

Use a disposable emulator. The collector replaces the selected package with
`adb install -r -t`, force-stops that package and clears all emulator log buffers.
The `-t` flag permits test-only debug APKs for the caller-selected, hash-checked
input only after the target is confirmed to be an emulator with 16 KB pages.
It refuses physical-device serials, does not start/stop AVDs, and does not
change any static scanner report. Python 3.11+ and SDK platform-tools are needed.
An x86_64 emulator observation is separate from ARM64 physical-device acceptance.

## Run an existing APK

Start an experimental 16 KB AVD through your usual emulator setup first. Verify
the image package and retain its installed `source.properties` / `package.xml`
along with the emulator version. Keep these SDK records separate from the
runtime observations: `--image-id` is explicitly **operator-declared**, while
OS release, API, ABI, fingerprint, AVD response and page size are collected from
actual commands. An image name alone never establishes 16 KB execution.

Example for the unchanged official
[Hello JNI Callback sample at `abb0d8ef36a5ee1be5cebc67025678f42970c393`](https://github.com/android/ndk-samples/tree/abb0d8ef36a5ee1be5cebc67025678f42970c393/hello-jniCallback):

```sh
python -B tools/16kb-runtime/runtime.py run \
  --serial emulator-5554 --apk path/to/app.apk \
  --expected-sha256 SHA256_FROM_THE_SAME_BUILD \
  --image-id 'system-images;android-35;google_apis_ps16k;x86_64' \
  --component com.example.hellojnicallback/.MainActivity \
  --library libhello-jnicallback.so \
  --probe-log-tag JniHandler \
  --probe-log-message 'Native Msg: TickerThread status: start ticking ...' \
  --output evidence/runtime-attempt-1
```

`--adb` can select an explicit platform-tools executable. Each output directory
must be new: preserve an unsuccessful attempt and choose a new directory for a
retry. The expected SHA must come from the APK producer or a retained same-build
artifact, rather than from a different ABI profile or a conventional stale path.

The source mapping for this event is explicit: `MainActivity.onResume()` calls
`stringFromJNI()` then `startTicks()`. Native `StartTicks` starts `UpdateTicks`,
which attaches its pthread to the JVM and calls `JniHandler.updateStatus` with
the selected message; that Java method logs under `JniHandler`. The event thus
observes this selected JNI thread/callback path. It does not assert that every
native library or every native function ran, nor that subsequent UI ticks or
long-running stability were verified. For another app, inspect its actual
source or an authenticated vendor probe before selecting a marker.

## Evidence and status

`report.json` uses schema `android-16kb-runtime/v1`. Every recorded command
contains its actual argument array, exit code, stdout, stderr, timeout flag,
start time and duration. Separate UTF-8 stdout/stderr files and their SHA-256
hashes bind the raw decoded command text to the JSON. Invalid UTF-8 bytes, if
present, are replaced during decoding. There is no shell execution on the host.

The report retains:

- Expected, before/after and installed base-APK SHA-256 values; the requested
  native entry and its packaged-byte hash for the observed emulator ABI.
- Emulator serial, separately declared image ID, observed page size, OS/API/ABI,
  fingerprint, AVD response, install/launch output and app PID. The system ABI
  (`environment.abi`) is separate from the installed package's actual
  `primaryCpuAbi` (`scope.app_abi`), observed through `dumpsys package` after
  the installed APK hash check. One explicit 64-bit app ABI must match both
  the environment and selected native entry; 32-bit, missing or ambiguous
  package ABI observations are `unable` and the app is not launched.
- Full startup logcat snapshots after force-stop and log clearing, including
  failures. A marker from another PID or tag cannot pass. The final app PID
  must remain the same when the selected event is observed.
- `boundaries.device_verified=false`, `physical_device_verified=false`,
  `all_native_libraries_loaded=false`, `static_report_modified=false`.

| Runtime status / exit | Meaning |
| --- | --- |
| `pass` / 0 | Same APK installed, launch succeeded, selected event observed in that app PID on an observed 16384-byte-page emulator. |
| `fail` / 1 | Actual installation/launch failure or an observed crash in the known app PID. |
| `unable` / 2 | 4 KB/unknown environment, unsupported ABI/split deployment, transport/command timeout, wrong APK hash, uncertain/multiple/changing PID, or selected event not observed before the probe deadline. |

No event before `--probe-timeout` (default 15 seconds) is **unable**, not proof
that the library is incompatible. A command timeout (default 120 seconds) keeps
its partial output and null exit code. A nonzero CI job alone is not a runtime
classification; read the JSON and the setup logs.
A missing, multiple or changed PID, including a `pidof` transport error, cannot
by itself establish an application failure and is recorded as `unable`.

An application can pass this scoped runtime observation while a static report
remains invalid, failed or not applicable for a different ABI/check. For example,
an APK with an unsupported experimental ABI can still contain the selected
x86_64 library. Neither result rewrites the other.

## Check saved evidence without ADB

```sh
python -B tools/16kb-runtime/runtime.py verify \
  --report evidence/runtime-attempt-1/report.json --apk path/to/the-same.apk
```

This rechecks the APK hash and raw-file hashes. A supplied `pass` must also have
the recorded install/hash/launch/PID/log steps in order, the observed 16 KB
environment and actual app ABI, matching native entry, and the restricted boundaries. Keep the
entire evidence directory together. It returns the recorded status and never
upgrades a failed or unavailable observation.

This is a consistency check, **not author authentication or remote attestation**.
An arbitrary external JSON file is not independent proof of execution. Retain
the trusted operator's original command log or the exact CI run/artifact link.
Consumers must compare the input APK hash, keep the runtime environment/scope
separate, and must not flip a static report's `device_verified` field based on
installation success or on a supplied file.

## Reusable CI and pinned real sample

The [reusable workflow](../.github/workflows/android-16kb-runtime.yml) accepts
a same-run artifact containing `app.apk` and the producer's SHA-256, plus the
component/library/log tag/message. It downloads the APK, boots API 35
`google_apis_ps16k` x86_64, runs this collector and retains the APK, raw logs,
image/emulator package metadata and JSON. `emulator-source.properties` and
`emulator-package.xml` describe the SDK's installed emulator package; they are
not a binary hash or a successful CLI version query. Retain the same run's raw
`Launch Emulator` log to compare its actual startup version with these records.
A metadata-copy failure fails the runner step even if it subsequently boots.
The emulator runner is pinned to
[`v2.37.0`, commit `e89f39f1abbbd05b1113a29cf4db69e7540cae5a`](https://github.com/ReactiveCircus/android-emulator-runner/tree/e89f39f1abbbd05b1113a29cf4db69e7540cae5a).
If setup cannot reach the collector, a separate `unable` report points to the
CI run log; it contains no runtime success claim.

The [official-sample caller](../.github/workflows/ndk-16kb-runtime-proof.yml)
runs for relevant pull requests and manual dispatch. It checks out the pinned
Android source, builds the unchanged app for x86_64 using AGP 8.13.0 / Gradle
8.13 / NDK 29.0.14206865 / CMake 4.1.0. The published Toolkit v0.15.0 exporter
is pinned to source commit `8f011ba3032726ae6259a1e9df9b30c419d1dd0b`; its
`SingleArtifact.APK` provider and `BuiltArtifactsLoader` select one debug APK.
The freeze step requires exactly one `APK:` result, validates that artifact's
metadata, application ID, variant, unique element/path, packaged x86_64 ABI
and copied hash, then retains the metadata and calls the reusable workflow.
It does not guess an `outputs/apk/debug` or `intermediates` directory; injected
deployment ABI builds can use a different artifact location. Build success and
a green protocol unit test
are separate from the actual runtime job and retained result.

To use this in another repository, upload the built `app.apk` as a same-run
artifact, expose its SHA-256 as a build-job output, then call
`LeeJUNhao791/android-delivery-workflows/.github/workflows/android-16kb-runtime.yml@COMMIT_SHA`
with the seven inputs shown in the official-sample caller. Pin a reviewed commit;
the reusable workflow checks out its own repository/commit, rather than assuming
its script exists in the caller repository.

No dependency migrations or automatic patches are inferred from a `.so` name.
Confirm actual dependency coordinates/versions and the vendor's official
documentation before proposing a replacement. This protocol needs no paid API.

中文：仅在实际观测到 `PAGE_SIZE=16384`、安装包哈希一致、启动成功、指定进程
出现经过源码核对的 JNI 日志事件时，才对该路径记 `pass`。4 KB、不支持、
超时或无事件记 `unable`，实际安装/启动/崩溃失败记 `fail`；模拟器不替代 ARM
真机，启动不代表所有 `.so` 均已加载。静态报告默认边界保持不变。
