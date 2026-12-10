# Luanti Settings / Back UI smoke evidence

This fixed scenario captures the first screen, opens Settings once and sends
standard Android Back once. The dedicated `luanti-ui-smoke.yml` workflow uses the same
API 35 `google_apis_ps16k` x86_64 image, SwiftShader options and default memory
settings as the existing Luanti selected-JNI workflow. It may first confirm the
exact Android fullscreen tutorial described below. All actual Settings and
returned-menu scenes require manual visual review; CI does not accept them.
The generic `runtime.py` protocol and its existing tests are unchanged.

The current hosted experiment first records a **minimum guest boot age of
120 seconds**, with a total preparation deadline of 180 runner seconds. This
does not mean the system is stable. RAM stays 2560 MiB and the GPU and JNI/probe
limits stay unchanged. The preparation stage records state, QEMU/page size, before/after
device UTC, every uptime sample, runner UTC start/end and actual elapsed wait.
Any failed command or unmet deadline stops before app installation/launch.
Its separate report, raw stdout/stderr and SHA manifest are retained under
`build/ui-probe-preparation/`. Previous immediate-first-boot failures remain
separate observations; this run is a prepared-emulator first-launch case.

The input is the official [Luanti 5.18.1 x86_64 APK](https://github.com/luanti-org/luanti/releases/download/5.18.1/luanti-5.18.1-x86_64.apk),
SHA-256 `79d119cae8b0505c251c03ce822ac5fb972c16ac46b61efb00de3476cb982d6b`.
The selected packaged `lib/x86_64/libluanti.so` SHA-256 is
`ad7c257adc70fc46edd458842ed8df9de0c837de61bd094ab24507fb2da725d0`.
The associated source is [commit d4692a5](https://github.com/luanti-org/luanti/tree/d4692a50d06084b2ad422a8c6b050693563225af).
The official APK does not identify its source revision and was not reproduced
locally. Preserve upstream LGPL-2.1-or-later engine text and separate asset/component
notices; the workflow retains `COPYING.LESSER`, `LICENSE.txt` and source URLs.

`MainActivity` extracts assets before launching `GameActivity`. The SDL
`nativeRunMain()` log occurs before its internal `dlopen` / `SDL_Main` call.
That event cannot establish a rendered first screen. In the pinned source,
[the main menu](https://github.com/luanti-org/luanti/blob/d4692a50d06084b2ad422a8c6b050693563225af/builtin/mainmenu/init.lua)
provides `open_settings`; the
[settings dialog](https://github.com/luanti-org/luanti/blob/d4692a50d06084b2ad422a8c6b050693563225af/builtin/common/settings/dlg_settings.lua)
provides local return handling. The fixed gear point comes from an actually
reviewed menu, while standard Android Back has source support through SDL's
AC_BACK / Irrlicht ESC mapping and dialog parent restoration. This does not launch a world,
download a game, log into an account or invoke an explicit network action. It
does not establish that background startup networking is disabled.

## Fixed Android fullscreen tutorial preparation

Run `48482703693/1` retained complete JNI evidence in PID 7418 and three
640×320 images, all visibly covered by Android's first-fullscreen tutorial.
That is not an unobstructed Luanti-menu result or proof that boot age caused
the earlier transport behavior to improve.

After saving `s05.png`, the probe makes one UIAutomator dump/pull and retains
`system-ui/fullscreen-before.xml` plus its hash. The fixed detector requires
exact `Viewing full screen` and one `Got it` node, both in package `android`,
resource IDs `android:id/immersive_cling_title` and `android:id/ok`, an enabled
clickable Android Button, and nonempty bounds wholly inside this PNG's size.
The button center comes from the retained XML, not a hard-coded screen point.
The original selected app PID must still be observed immediately before input.
An observed PID replacement is still a failure and blocks the confirmation.

The API 35 [ImmersiveModeConfirmation implementation](https://android.googlesource.com/platform/frameworks/base/+/android15-release/services/core/java/com/android/server/wm/ImmersiveModeConfirmation.java)
uses the system UI context and core `immersive_mode_cling` layout. In this
reference implementation, ContextImpl's system UI context retains the system
LoadedApk package `android`; the core layout defines that title ID and `ok`
Button. The actual future hierarchy must match this fixed identity. A different
package, locale, ID, ambiguity, invalid bounds or missing title causes no tap.
No generic text/coordinate interface or new dependency is introduced.

On a match the script sends one confirmation tap, waits one second, and saves
`screenshots/system-confirmation-after.png`. That extra image remains separate
from the three scheduled probe snapshots. It records an input being sent, not
successful dismissal or native-menu semantics. Root and independent acceptance
must inspect the actual post-input image. Missing or unmatched dialogs remain
recorded with visual acceptance pending. There is no repeated hierarchy dump at
every frame and no retry or fallback tap.

The collect-return time origin is unchanged. `s15.png` and `s30.png` retain their
scheduled offsets and actual command/capture times, even if the hierarchy dump
delays a capture. The observation window is not restarted. Segmented logs,
all app PID history, strict JNI requirements and pending visual boundaries remain.

## Fixed Settings / Back sequence

Run `48492593583/1` retained complete JNI evidence in PID10118 and an actual
640x320 unobstructed menu after the tutorial confirmation. Root reviewed all
four images. The observed top-right Settings gear supplies fixed point
`(541,41)`; this does not establish a Settings-open or Back result yet.

After `s30`, save fresh `menu-before-settings.png` and query the original PID.
Only if this attempt's screencap and pull both succeed without timeout, its
PNG has dimensions640x320 and that PID matches, send one tap at the fixed gear.
After one second save `settings.png` and query the PID again. The same current
capture/dimension/PID gate must pass, and the tap command must have completed,
before one `input keyevent4` is sent. A failed input still gets its immediate
diagnostic image but cannot authorize the next input.

Record actual Back-command completion. After one second save
`returned-menu.png` and query the PID. If the command and current evidence are
complete, retain the first returned screenshot's completion as a second clock
origin and wait until at least30 seconds after it before saving
`returned-menu-30s.png` and querying the PID. Record both actual final-image
deltas: after Back completion and after returned-image completion. The original
collect-return clock and5/15/30 offsets are unchanged. The post-JNI stream stays
open through this sequence, then stops/is waited before the final dump.

Each image, input argv/exit/timeout, command UTC start/duration, actual delay and
PID sample is retained. A replacement/death remains `fail`; incomplete evidence
remains `unable`. A PNG header, live PID or successful injected input cannot
prove the app handled Settings or returned to its menu. The machine can only
produce `pending_visual`. Root and an independent reviewer must inspect every
actual frame and reject UI acceptance if any scene is wrong. No classifier,
native UIAutomator semantic assumption, extra navigation, game/download/account
action or runtime source modification is used.

## Fixed probe and retained evidence

On an already running disposable emulator, the hosted workflow executes:

```sh
python -B tools/16kb-runtime/luanti_ui_smoke.py prepare \
  --serial emulator-5554 --output build/ui-probe-preparation
python -B tools/16kb-runtime/luanti_ui_smoke.py probe \
  --serial emulator-5554 --apk candidate/app.apk --output build/ui-probe
python -B tools/16kb-runtime/luanti_ui_smoke.py verify \
  --apk candidate/app.apk --output build/ui-probe
```

The output directory must be new. The helper reuses the existing collector's
APK install/hash, observed page size and ABI, component, native event, raw
command serialization and verifier. It also retains:

- Preclear full logcat; immediately prelaunch UTC/uptime, boot completion,
  `/proc/meminfo`, system memory, process list, activity process/activity and
  window state. Preclear logs are diagnostic context, excluded from scenario
  failure classification.
- The original collector's cleared-buffer logcat snapshots cover launch/JNI.
  Only after its real saved report verifies as `pass` does a post-JNI stream
  start. After observation/final diagnostics, that client is stopped and waited
  for before one real final dump. At most one collector-started logcat client
  runs at a time; guest-owned log readers are unchanged. These are segments,
  not a claim of seamless continuous launch coverage. Each segment references
  actual commands, raw paths/hashes, UTC starts and durations; the stream also
  records stop UTC. Any retained early app termination or replacement still
  fails. Missing required logs or a selected-PID start event remains `unable`.
  A non-pass original collector result never starts the post-JNI stream or
  becomes a passed JNI result.
- PNG screenshots at scheduled runner-monotonic offsets 5, 15 and 30 seconds
  **after `runtime.collect` returns**. They are not exactly those offsets after
  the device's JNI log event. Commands retain actual UTC starts/durations and
  runner-monotonic offsets; snapshot completion offsets are recorded too.
  Device UTC and uptime are separate observations, not runner-clock arithmetic.
- If JNI collection is `unable` after the same installed APK, observed 16 KB
  emulator, successful launch and known PID are confirmed, retain one
  `failure.png` instead of the three scheduled captures. Also record post-failure
  ADB state/version, logd/adbd state and PIDs, logcat PIDs/buffer metadata, and
  final memory/process/Activity diagnostics. Attempt the single failure PNG
  after final-health collection, allowing an observed transient transport loss
  to recover first. Earlier offline output remains intact; this is a recording
  improvement after the JNI outcome, not the startup experiment's causal factor.
  The JNI result remains `unable`;
  this image is diagnostic context and cannot establish a passed smoke. No
  capture follows an unverified environment or unconfirmed launch.
- Per-snapshot PID, foreground activity and app memory; final system diagnostics;
  stdout/stderr, command arguments, exit codes, timeouts and file hashes. PNG
  dimensions/header are checked; rendered contents require visual inspection.
- Original JNI report under `jni/`, app-specific report under `observation/`,
  screenshots under `screenshots/`, and a SHA-256 manifest covering every saved
  file. `verify` checks integrity and JNI consistency; it does not authenticate
  the producer or perform a visual review.

The artifact also retains SDK image/emulator package metadata, runner memory
and available AVD `config.ini` / `hardware-qemu.ini`. Missing configuration must
remain visible during review rather than being guessed from an action default.

## Meaning of status

| Probe status / exit | Meaning |
| --- | --- |
| `pending_visual` / 0 | JNI evidence and required probe files collected, no sampled PID replacement or retained app termination/crash observed. Screenshots have not been accepted. |
| `fail` / 1 | Actual app failure, any retained same-package process termination/crash, multiple app PIDs, or confirmed selected-PID replacement/disappearance. Images and diagnostics are still saved. |
| `unable` / 2 | Setup, required diagnostics/log stream, input identity, JNI or screenshot evidence incomplete. |

CI green means successful evidence collection only. The report always keeps
`visual_status=pending` and `ui_smoke_passed=false`. A PID may die and restart
between samples: retained core snapshots, post-JNI stream and final dump are
also inspected, not just `pidof`. Buffer snapshots can miss events; coverage
is not claimed to be gapless.
No finite probe establishes long-term stability; missing log events are not
proof that an unobserved event never occurred.

Acceptance requires Root and independent review of the real first-screen,
Settings, returned-menu and final images. The30-second observation after the
first retained return image must preserve the original PID and all observed
same-package history from launch. Input-command success or a native surface in
UIAutomator alone cannot prove the app handled the operation. No ARM hardware,
all-library or gameplay acceptance follows from this x86_64 menu scenario.

## Earlier PID reclamation

Historical run `48463984051/1` selected PID 2352. Its retained device-clock log
also shows PID 2278 starting at `03:25:15.330` for `next-top-activity`, killed by
LMK at `.510` with `oom_score_adj=905`, then reported `cch+5 CEM` / state 19 and
SIGKILL. That PID has no retained `MainActivity`, extraction or SDL startup log.
PID 2352 starts as `top-activity` at `.982`; its extraction completes at
`03:25:19.268`, native launch starts at `.889`, the SDL marker occurs at
`03:25:20.151`, and graphics driver startup follows. The final retained log ends
near `03:25:20.306`; there is no screenshot proving the menu.

The same raw window contains 21 LMK kills across app/system packages and
overlapping first-boot broadcast work. Immediate cause: system LMK while the
first app process was still classified as cached. There is no retained native
crash evidence for PID 2278. The old run lacks live meminfo and AVD memory
configuration, so it cannot isolate a particular RAM setting or establish that
memory-pressure behavior has been fixed. Device and runner timestamps differ
and must not be treated as a common clock. This probe retains the missing
diagnostics without silently changing RAM or relabeling the old run stable.

The first hosted UI probe, run `48476872711/1` at commit `a66aea4`, was `unable`:
the last JNI logcat command and continuous reader both exited 255, with empty
stderr. The final dump ended after 61,440 bytes inside an older log line. PID
3001 reached asset extraction; neither a native marker nor a menu image was
retained. The stream ended before collector termination. Its 45 system LMK
records do not identify a killed logcat/logd/adbd process, and the retained
output contains no app crash or death for PID 3001. Effective hardware memory
was 2560 MiB; the template `config.ini` value of `96M` is not effective memory.
The source of the logging/transport interruption remains unresolved. The
failure-diagnostic branch fills the missing post-failure evidence without
collector retries, altering memory/timeouts or accepting partial JNI/UI
evidence. The original artifact and first candidate freeze remain unchanged.

The next run `48479440707/1` retained initial PID 3360's LMK termination and
replacement PID 3435, so its overall result correctly remained `fail` while JNI
was `unable`. Initial failure-health commands observed ADB offline; log-buffer
inspection then waited for the device and succeeded, and all final-health
commands succeeded. Uptime increased from 40.30 to 46.87 seconds; logd PID 139
and adbd PID 431 stayed the same. There is no observed guest reboot or daemon
replacement. The final foreground activity was GameActivity, with no PNG/JNI
acceptance. The host log contains startup ADB-offline messages but no retained
fatal/segfault/OOM at the interruption; emulator cleanup followed final health.

The minimum-boot-age experiment tests whether moving app launch away from the
observed early pre-boot/broadcast and LMK load helps retain complete JNI and
normal screenshots. If app reclamation or ADB loss persists, that does not
support this hypothesis and requires a different diagnosis. Any app PID death
or replacement from this new launch still fails; the original JNI evidence and
30-second observation remain required. This is not an acceptance of old runs.

Run `48487917849/1` still observed ADB offline after the 120-second condition,
with incomplete JNI logging, no selected PID and no screenshot or input. This
shows that boot age alone is not sufficient to avoid the interruption. The
next experiment changes only collector log-reader scheduling as described
above, while retaining the preparation condition. Run `48492593583/1` collected
JNI and visible-menu evidence under that schedule; it does not isolate reader
interference as a cause. Another interruption does not justify
repeating the same candidate until a green result appears. Earlier failures
and the successful JNI-only control remain separate evidence.
