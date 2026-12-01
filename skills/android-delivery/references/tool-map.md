# External tools and invocation

Acquire the following source repositories separately, inspect their instructions,
and record the actual checked-out commit. This folder is self-contained as a
workflow description; it intentionally does not vendor external executables.

| Tool | Source | Working directory |
| --- | --- | --- |
| aar-diff | https://github.com/LeeJUNhao791/aar-diff | Repository root |
| APK alignment | https://github.com/LeeJUNhao791/android-sdk-toolkit | Repository root |
| AAB preflight | https://github.com/LeeJUNhao791/android-delivery-workflows | Repository root |
| droid-chaos | https://github.com/LeeJUNhao791/droid-chaos | Repository root |

The following are command templates, not a script to execute wholesale. Replace
paths with actual absolute paths; quote paths containing spaces. Each row has a
different working directory. Python 3.11+ supports this combined workflow.

## SDK compatibility

```sh
python -m aar_diff "/inputs/old.aar" "/inputs/new.aar" --out "/evidence/new-diff"
```

Exit 0: compatible static checks; 1: breaking changes; 2: invalid input/output.
Requires an actual baseline and candidate; runtime JNI behavior is not checked.

## Final APK alignment

```sh
python skills/apk-page-size-check/scripts/check_apk.py "/inputs/app.apk" --output-dir "/evidence/new-alignment"
```

Exit 0: applicable alignment checks pass; 1: alignment failure; 2: invalid input
or report error; 3: no ARM64/x86-64 libraries and no applicable ZIP issue.
Exit 3 is not evidence of successful 16 KB device execution. The checker does
not require a device. Optional AAR provenance inputs belong to the checker docs.

## Signed AAB contract

```sh
python tools/aab-preflight/preflight.py "/inputs/app.aab" --expect "/inputs/release.json" --bundletool "/tools/bundletool.jar" --report-dir "/evidence/new-aab"
```

Needs JDK 17 and the repository-documented bundletool. The user supplies expected
application ID, version code/name, certificate SHA-256 and previous version code
when applicable. Exit 0: pass; 1: rejected; 2: setup/input error. Missing Java,
bundletool or contract is NOT_RUN/blocked, not an AAB failure or pass.

## Scenario preparation and explicit simulation

```sh
python -m droid_chaos scaffold "/inputs/app.apk" --out "/evidence/new-scenario.json"
python -m droid_chaos validate "/evidence/new-scenario.json"
```

Execute validation only if scaffolding produced the requested file. Generation
does not install the APK. Exit 2 includes absent/ambiguous launcher refusal.

When the user explicitly requests a mock run and supplies a matching fixture:

```sh
python -m droid_chaos run "/evidence/new-scenario.json" --mock-fixture "/inputs/mock.json" --out "/evidence/new-mock"
```

Exit 0: mock assertions pass; 1: mock assertion failure; 2: invalid input/setup.
Preserve `execution_mode=mock_simulation`, `is_real_device_evidence=false` and the
report's simulation banner. Never replace `--mock-fixture` with a device selector
because a fixture is missing. Parent `/evidence` must already exist in all examples.
