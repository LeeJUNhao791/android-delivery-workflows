---
name: android-delivery
description: Coordinate offline Android SDK upgrade and APK/AAB delivery review using existing aar-diff, Android SDK Toolkit, AAB preflight and droid-chaos tools. Use when a user asks what to check before handing off an Android build, how to interpret static failures, or how to prepare an explicitly simulated recovery scenario.
license: MIT
compatibility: Python 3.11+, separately acquired tool source checkouts; AAB inspection additionally needs JDK 17 and bundletool.
---

# Android delivery review

This skill routes work to existing tools; copying this folder does not install
those tools. Resolve their source directories first using
[the tool map](references/tool-map.md). Run module commands with that tool's
checkout as the working directory and use absolute input/output paths.

## 1. Establish the requested evidence

Identify the supplied artifact type, baseline (if any), desired checks, and an
unused output location. Record tool checkout commits and input SHA-256 values.
Ask only for missing inputs needed by the selected check. Never manufacture an
old SDK, signing certificate expectation, previous version, or device result.
Use existing authorization for the task; these instructions grant no permissions.

## 2. Select only relevant checks

| Input / question | Check | Meaning |
| --- | --- | --- |
| Old and new AAR/JAR/APK | aar-diff | Static compatibility changes |
| Final APK, native alignment | apk-page-size-check | ELF/ZIP alignment; no native libs can be not-applicable |
| Signed AAB plus expected identity/version/certificate | AAB preflight | Contract and signature checks; not store approval |
| APK, recovery scenario preparation | droid-chaos scaffold then validate | Static scenario only; not device execution |
| Explicit offline simulation request | droid-chaos run with supplied mock fixture | Synthetic assertions, not real recovery |

Do not run every tool automatically. AAR compatibility does not establish final
APK ZIP alignment. APK checks do not replace AAB checks. Missing baseline means
compatibility comparison is not run, rather than passed.

## 3. Preserve failures and evidence boundaries

Follow the command/exit map in [tool-map.md](references/tool-map.md). Capture each
exit code immediately, with stdout/stderr and output file paths. Do not convert
invalid input, unavailable prerequisites, or not-applicable checks into a pass.
Stop dependent stages after a failed prerequisite; unrelated read-only checks
can continue if still requested. Keep original artifacts unchanged.

Use new report directories with existing parents. A failed command can leave
partial evidence: retain it and choose a new output path on retry. Do not delete
or overwrite a user's report to make a rerun succeed.

## 4. Keep device execution separate

This workflow's default scope is offline static inspection and explicitly
requested MOCK. It does not select a connected device, run ADB, install an APK,
toggle radios, clear logs, kill processes, or upload to a store. A request for
real device work requires a separately scoped device workflow and identified
target; if the user deferred it, record NOT_RUN and finish the offline work.

For multiple or absent launchers, retain scaffold's refusal. Present the inspected
activities for user selection; a manually prepared scenario needs top-level and
per-step activities checked, then validation. Never pick the first activity merely
to produce a file. Do not invent a mock fixture to claim the APK recovered.

## 5. Deliver a useful handoff

Use [the report template](references/handoff.md). Distinguish static_pass,
static_fail, invalid, not_applicable, not_run and mock_pass/mock_fail. Report
missing inputs and next actions alongside concrete file/entry diagnostics.
No aggregate “release ready” claim follows from this offline workflow alone.
Only describe commands actually executed as executed; a proposed command is a
plan, and a supplied report is imported evidence until independently reproduced.
