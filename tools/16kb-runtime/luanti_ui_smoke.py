"""Fixed Luanti screenshot probe; collection success is never visual acceptance."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import runtime

SCHEMA = "luanti-ui-probe/v1"
APK_SHA256 = "79d119cae8b0505c251c03ce822ac5fb972c16ac46b61efb00de3476cb982d6b"
NATIVE_SHA256 = "ad7c257adc70fc46edd458842ed8df9de0c837de61bd094ab24507fb2da725d0"
PACKAGE = "net.minetest.minetest"
OFFSETS = (5, 15, 30)


def process_history(log, selected_pid, observed_pids):
    lines = list(dict.fromkeys(line for line in log.splitlines() if PACKAGE in line and any(
        marker in line for marker in ("Start proc ", "am_proc_start:", "am_proc_died:",
                                     "am_kill:", "has died:", "lowmemorykiller: Kill ", "Killing "))))
    pids = {selected_pid} if selected_pid else set()
    for line in lines:
        match = re.search(r"Start proc (\d+):" + re.escape(PACKAGE) + r"/", line)
        if not match:
            match = re.search(r"am_proc_start: \[\d+,(\d+),\d+," + re.escape(PACKAGE) + r",", line)
        if match:
            pids.add(match[1])
    crashes = [line for line in log.splitlines() if (match := runtime.LOG_LINE.match(line))
               and match[1] in pids and ((match[2].strip() == "AndroidRuntime" and "FATAL EXCEPTION" in match[3])
                                      or (match[2].strip() == "libc" and "Fatal signal" in match[3]))]
    return {"app_pids": sorted(pids, key=int), "lines": lines, "crash_lines": list(dict.fromkeys(crashes)),
            "multiple_app_pids_observed": len(pids) > 1,
            "termination_observed": any(any(marker in line for marker in
                ("am_proc_died:", "am_kill:", "has died:", "lowmemorykiller: Kill ", "Killing ")) for line in lines),
            "crash_observed": bool(crashes),
            "selected_pid_changed": any(pid != selected_pid for pid in observed_pids)}


def png_size(data):
    if len(data) < 24 or data[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR":
        raise ValueError("Screenshot lacks a PNG IHDR header.")
    size = list(struct.unpack(">II", data[16:24]))
    if not all(size):
        raise ValueError("Screenshot dimensions are zero.")
    return size


def pid_sample(entry):
    output = entry["stdout"].strip()
    if entry["timed_out"] or entry["stderr"].strip():
        return None
    if entry["exit_code"] == 0 and re.fullmatch(r"\d+(?:\s+\d+)*", output):
        return output
    if entry["exit_code"] == 1 and not output:
        return ""
    return None


def fullscreen_button(xml, size):
    result = {"status": "not_matched", "input_sent": False}
    try:
        nodes = list(ET.fromstring(xml).iter("node"))
    except ET.ParseError as error:
        return {**result, "reason": str(error)}
    titles = [node for node in nodes if node.get("text") == "Viewing full screen"]
    buttons = [node for node in nodes if node.get("text") == "Got it"]
    if len(titles) != 1 or len(buttons) != 1:
        return {**result, "reason": "Exact tutorial title and one confirmation button were not uniquely present."}
    title, button = titles[0], buttons[0]
    result.update(title_node=dict(title.attrib), button_node=dict(button.attrib))
    # API 35's ImmersiveModeConfirmation inflates the core layout from the system (android) context.
    if (title.get("package") != "android" or button.get("package") != "android"
            or title.get("resource-id") != "android:id/immersive_cling_title"
            or button.get("resource-id") != "android:id/ok" or button.get("class") != "android.widget.Button"
            or button.get("enabled") != "true" or button.get("clickable") != "true"):
        return {**result, "reason": "Nodes do not match the fixed API 35 Android tutorial identity."}
    match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", button.get("bounds", ""))
    if not match:
        return {**result, "reason": "Confirmation button bounds are invalid."}
    left, top, right, bottom = bounds = list(map(int, match.groups()))
    if not (0 <= left < right <= size[0] and 0 <= top < bottom <= size[1]):
        return {**result, "reason": "Confirmation button bounds exceed the current screenshot or have no area."}
    return {**result, "status": "matched", "bounds": bounds, "center": [(left + right) // 2, (top + bottom) // 2]}


def acknowledge_fullscreen(step, screenshot, root, size, selected_pid):
    directory = root / "system-ui"
    directory.mkdir()
    remote = "/data/local/tmp/luanti-fullscreen.xml"
    local = directory / "fullscreen-before.xml"
    result = {"status": "not_matched", "input_sent": False, "before_screenshot": "screenshots/s05.png",
              "xml_file": "system-ui/fullscreen-before.xml"}
    dumped = step("fullscreen_dump", "shell", "uiautomator", "dump", remote)
    pulled = step("fullscreen_pull", "pull", remote, str(local))
    if any(entry["exit_code"] != 0 or entry["timed_out"] for entry in (dumped, pulled)):
        return {**result, "reason": "Cannot retain the system tutorial hierarchy; no input sent."}
    try:
        result.update(xml_sha256=runtime.sha256(local))
        result.update(fullscreen_button(local.read_text(encoding="utf-8"), size))
    except (OSError, UnicodeError) as error:
        return {**result, "reason": str(error)}
    if result["status"] != "matched":
        return result
    entry = step("fullscreen_pid", "shell", "pidof", PACKAGE)
    result.update(pid_check_attempted=True, observed_pid_sample=pid_sample(entry))
    if result["observed_pid_sample"] != selected_pid:
        return {**result, "status": "pid_blocked", "reason": "Original selected PID is not confirmed; no input sent."}
    tap = step("fullscreen_confirm_tap", "shell", "input", "tap", *map(str, result["center"]))
    result["input_sent"] = tap["exit_code"] == 0 and not tap["timed_out"]
    result["status"] = "input_sent" if result["input_sent"] else "input_failed"
    if result["input_sent"]:
        time.sleep(1)
        result["after_screenshot"] = screenshot("system-confirmation-after", 5)
    return result


def settings_back_scenario(step, screenshot, selected_pid):
    result = {"status": "unable", "visual_status": "pending", "snapshots": [], "observed_pid_samples": [],
              "settings_point": [541, 41], "back_keyevent": 4, "post_return_capture_minimum_seconds": 30,
              "reason": "Required current capture or original PID is unavailable; no next input sent."}

    def capture(label):
        shot = screenshot(label, None)
        completed = time.monotonic()
        completed_utc = datetime.now(timezone.utc).isoformat()
        result["snapshots"].append(shot)
        pid = pid_sample(step(f"{label}_pid", "shell", "pidof", PACKAGE))
        result["observed_pid_samples"].append(pid)
        return (shot["capture_commands_succeeded"] and shot.get("size") == [640, 320]
                and "error" not in shot and pid == selected_pid), completed, completed_utc

    valid, _, _ = capture("menu-before-settings")
    if not valid:
        return result
    tap = step("settings_open_tap", "shell", "input", "tap", "541", "41")
    time.sleep(1)
    valid, _, _ = capture("settings")
    if tap["exit_code"] != 0 or tap["timed_out"]:
        result["reason"] = "Settings tap command is incomplete; no Back input sent."
        return result
    if not valid:
        return result
    back = step("settings_back_key", "shell", "input", "keyevent", "4")
    back_completed = time.monotonic()
    result["back_command_completed_runner_utc"] = datetime.now(timezone.utc).isoformat()
    time.sleep(1)
    valid, returned_at, returned_utc = capture("returned-menu")
    result["returned_capture_completed_runner_utc"] = returned_utc
    if back["exit_code"] != 0 or back["timed_out"]:
        result["reason"] = "Back command is incomplete; final observation not completed."
        return result
    if not valid:
        return result
    time.sleep(max(0, returned_at + 30 - time.monotonic()))
    valid, final_at, final_utc = capture("returned-menu-30s")
    result.update(post_back_observation_elapsed_seconds=round(final_at - back_completed, 3),
                  post_return_capture_observation_elapsed_seconds=round(final_at - returned_at, 3),
                  final_capture_completed_runner_utc=final_utc)
    if valid and final_at - returned_at >= 30:
        result.update(status="pending_visual", reason="Fixed inputs and required evidence retained; actual Settings and returned-menu scenes require visual review.")
    return result


def write_manifest(root):
    files = sorted(path for path in root.rglob("*") if path.is_file() and path.name != "SHA256SUMS")
    (root / "SHA256SUMS").write_text("".join(
        f"{runtime.sha256(path)}  {path.relative_to(root).as_posix()}\n" for path in files), encoding="utf-8")


def verify_manifest(root):
    names = set()
    for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        path = Path(name)
        if (path.anchor or ".." in path.parts or name in names
                or not re.fullmatch(r"[A-Za-z0-9_./-]+", name) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise ValueError("Invalid evidence manifest entry.")
        names.add(name)
        if runtime.sha256(root / path) != digest:
            raise ValueError(f"Evidence hash differs: {name}")
    actual = {path.relative_to(root).as_posix() for path in root.rglob("*")
              if path.is_file() and path.name != "SHA256SUMS"}
    if names != actual:
        raise ValueError("Evidence manifest file set differs.")


def prepare(args, execute=runtime.run_command, clock=time.monotonic, sleep=time.sleep):
    """Observe a fixed minimum guest boot age, without asserting system stability."""
    started = clock()
    deadline = started + 180
    report = {"schema": "luanti-boot-age/v1", "status": "unable", "reason": "Preparation has not completed.",
              "minimum_guest_uptime_seconds": 120, "maximum_preparation_seconds": 180, "poll_interval_seconds": 5,
              "started_runner_utc": datetime.now(timezone.utc).isoformat(), "commands": [],
              "guest_uptime_before_seconds": None, "guest_uptime_after_seconds": None,
              "system_stability_verified": False}

    def step(name, *tail):
        remaining = deadline - clock()
        if remaining <= 0:
            raise runtime.Stopped("unable", "Preparation deadline expired before the fixed boot-age condition was met.")
        entry = execute(name, [args.adb, "-s", args.serial, *tail], min(30, remaining))
        report["commands"].append(entry)
        if entry["exit_code"] != 0 or entry["timed_out"]:
            raise runtime.Stopped("unable", f"{name}: preparation command unavailable; app collection was not started.")
        if clock() > deadline:
            raise runtime.Stopped("unable", "Preparation command finished after the fixed deadline; app collection was not started.")
        return entry["stdout"].strip()

    try:
        for name, tail, expected in (
            ("prepare_state", ("get-state",), "device"),
            ("prepare_qemu", ("shell", "getprop", "ro.kernel.qemu"), "1"),
            ("prepare_page_size", ("shell", "getconf", "PAGE_SIZE"), "16384"),
        ):
            if step(name, *tail) != expected:
                raise runtime.Stopped("unable", "Preparation requires the selected observed 16 KB emulator.")
        step("prepare_device_utc_before", "shell", "date", "-u", "+%Y-%m-%dT%H:%M:%S%z")
        while True:
            output = step("prepare_uptime", "shell", "cat", "/proc/uptime")
            if not re.fullmatch(r"\d+(?:\.\d+)?\s+\d+(?:\.\d+)?", output):
                raise runtime.Stopped("unable", "Cannot observe guest uptime for the fixed preparation condition.")
            uptime = float(output.split()[0])
            if report["guest_uptime_before_seconds"] is None:
                report["guest_uptime_before_seconds"] = uptime
            report["guest_uptime_after_seconds"] = uptime
            if uptime >= 120:
                step("prepare_device_utc_after", "shell", "date", "-u", "+%Y-%m-%dT%H:%M:%S%z")
                report.update(status="condition_met", reason="Observed guest uptime is at least 120 seconds; system stability is not asserted.")
                break
            sleep(min(5, max(0, deadline - clock())))
    except runtime.Stopped as stopped:
        report.update(status=stopped.status, reason=stopped.reason)
    report["completed_runner_utc"] = datetime.now(timezone.utc).isoformat()
    report["elapsed_runner_seconds"] = round(clock() - started, 3)
    runtime.save_report(report, args.output.resolve())
    write_manifest(args.output.resolve())
    return report


def collect(args):
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    (root / "screenshots").mkdir()
    report = {"schema": SCHEMA, "status": "unable", "visual_status": "pending", "scenario": "fixed_settings_back_with_android_tutorial_preparation",
              "reason": "Probe has not completed.", "selected_pid": None, "snapshots": [], "commands": [],
              "clock_basis": "Offsets use runner monotonic time since runtime.collect returned, not device JNI event time.",
              "boundaries": {"ui_smoke_passed": False, "physical_device_verified": False,
                             "all_native_libraries_loaded": False, "gameplay_verified": False}}
    report["system_fullscreen_prompt"] = {"status": "not_attempted", "input_sent": False}
    report["settings_back"] = {"status": "not_attempted", "visual_status": "pending"}
    prefix = [args.adb, "-s", args.serial]
    collected_at = None
    stream = None
    stream_files = []
    stream_entry = None
    stream_started = None

    def record(name, *tail):
        started = time.monotonic()
        entry = runtime.run_command(name, [*prefix, *tail], 30)
        entry["elapsed_since_collect_return_seconds"] = None if collected_at is None else round(started - collected_at, 3)
        report["commands"].append(entry)
        return entry

    def diagnostics(label):
        for suffix, command in (
            ("device_utc", ("shell", "date", "-u", "+%Y-%m-%dT%H:%M:%S%z")),
            ("uptime", ("shell", "cat", "/proc/uptime")),
            ("boot_completed", ("shell", "getprop", "sys.boot_completed")),
            ("meminfo", ("shell", "cat", "/proc/meminfo")),
            ("system_memory", ("shell", "dumpsys", "meminfo")),
            ("processes", ("shell", "ps", "-A")),
            ("activity_processes", ("shell", "dumpsys", "activity", "processes")),
            ("activities", ("shell", "dumpsys", "activity", "activities")),
            ("windows", ("shell", "dumpsys", "window", "windows")),
        ):
            record(f"{label}_{suffix}", *command)

    def screenshot(label, offset):
        remote = f"/data/local/tmp/luanti-ui-probe-{label}.png"
        captured = record(f"{label}_screencap", "shell", "screencap", "-p", remote)
        local = root / "screenshots" / f"{label}.png"
        pulled = record(f"{label}_pull", "pull", remote, str(local))
        shot = {"offset_seconds": offset, "file": f"screenshots/{label}.png",
                "capture_commands_succeeded": all(entry["exit_code"] == 0 and not entry["timed_out"] for entry in (captured, pulled)),
                "captured_runner_elapsed_seconds": round(time.monotonic() - collected_at, 3),
                "capture_phase": ("after_final_health" if label == "failure" else
                                  "after_system_confirmation" if label == "system-confirmation-after" else
                                  "fixed_settings_back" if offset is None else "scheduled_offset")}
        try:
            shot.update(size=png_size(local.read_bytes()), sha256=runtime.sha256(local))
        except (OSError, ValueError) as error:
            shot["error"] = str(error)
        return shot

    def execute_jni(name, argv, timeout):
        if name == "clear_logcat":
            record("preclear_logcat", "logcat", "-d", "-b", "all", "-v", "threadtime")
        if name == "launch":
            diagnostics("prelaunch")
            report["launch_runner_utc"] = datetime.now(timezone.utc).isoformat()
        return runtime.run_command(name, argv, timeout)

    jni_args = SimpleNamespace(apk=args.apk, expected_sha256=APK_SHA256, serial=args.serial, adb=args.adb,
        image_id="system-images;android-35;google_apis_ps16k;x86_64", component=PACKAGE + "/.MainActivity",
        library="libluanti.so", probe_log_tag="SDL", probe_log_message="nativeRunMain()",
        probe_timeout=15, command_timeout=120)
    jni = runtime.collect(jni_args, execute_jni)
    collected_at = time.monotonic()
    report["collect_return_runner_utc"] = datetime.now(timezone.utc).isoformat()
    runtime.save_report(jni, root / "jni")
    verified = runtime.verify_report(root / "jni/report.json", args.apk.resolve())
    report["jni_status"] = jni["status"]
    report["jni_verification_status"] = verified["status"]
    report["selected_pid"] = jni["scope"].get("pid")
    observed_pids = []
    capture_offsets = OFFSETS if jni["status"] == "pass" and verified["status"] == "pass" else ()
    failure_diagnostic = (jni["status"] == "unable" and jni["environment"].get("type") == "emulator"
        and jni["environment"].get("page_size") == 16384
        and jni["artifact"].get("installed_sha256") == APK_SHA256
        and bool(re.fullmatch(r"\d+", report["selected_pid"] or ""))
        and any(entry["name"] == "launch" and runtime.launch_status(entry) == "pass" for entry in jni["commands"]))
    if failure_diagnostic:
        capture_offsets = (0,)
    expected_pid_samples = len(capture_offsets) + 1
    report["failure_diagnostic_only"] = failure_diagnostic
    try:
        if jni["status"] == "pass" and verified["status"] == "pass":
            stream_started = time.monotonic()
            stream_entry = {"name": "logcat_stream", "argv": [*prefix, "logcat", "-b", "all", "-v", "threadtime"],
                            "started_at": datetime.now(timezone.utc).isoformat(), "timed_out": False,
                            "exit_code": None, "stdout": "", "stderr": "",
                            "elapsed_since_collect_return_seconds": round(stream_started - collected_at, 3)}
            for suffix in ("stdout", "stderr"):
                stream_files.append((root / f"logcat-stream.{suffix}.txt").open("wb"))
            try:
                stream = subprocess.Popen(stream_entry["argv"], stdout=stream_files[0], stderr=stream_files[1])
            except OSError as error:
                stream_entry["error"] = str(error)
        if capture_offsets:
            for offset in capture_offsets:
                time.sleep(max(0, collected_at + offset - time.monotonic()))
                label = "failure" if failure_diagnostic else f"s{offset:02}"
                pid = record(f"{label}_pid", "shell", "pidof", PACKAGE)
                if (sample := pid_sample(pid)) is not None:
                    observed_pids.append(sample)
                record(f"{label}_device_utc", "shell", "date", "-u", "+%Y-%m-%dT%H:%M:%S%z")
                if not failure_diagnostic:
                    shot = screenshot(label, offset)
                    report["snapshots"].append(shot)
                    if (offset == OFFSETS[0] and shot["capture_commands_succeeded"] and "size" in shot
                            and pid_sample(pid) == report["selected_pid"]):
                        prompt = acknowledge_fullscreen(record, screenshot, root, shot["size"], report["selected_pid"])
                        report["system_fullscreen_prompt"] = prompt
                        if prompt.get("pid_check_attempted"):
                            expected_pid_samples += 1
                            if prompt["observed_pid_sample"] is not None:
                                observed_pids.append(prompt["observed_pid_sample"])
                record(f"{label}_activities", "shell", "dumpsys", "activity", "activities")
                record(f"{label}_app_memory", "shell", "dumpsys", "meminfo", PACKAGE)
            if not failure_diagnostic:
                report["settings_back"] = settings_back_scenario(record, screenshot, report["selected_pid"])
                samples = report["settings_back"]["observed_pid_samples"]
                expected_pid_samples += len(samples)
                observed_pids.extend(sample for sample in samples if sample is not None)
            if failure_diagnostic:
                for suffix, command in (
                    ("state", ("get-state",)), ("adb_version", ("version",)),
                    ("logd_state", ("shell", "getprop", "init.svc.logd")),
                    ("adbd_state", ("shell", "getprop", "init.svc.adbd")),
                    ("logd_pid", ("shell", "pidof", "logd")),
                    ("adbd_pid", ("shell", "pidof", "adbd")),
                    ("logcat_pids", ("shell", "pidof", "logcat")),
                    ("log_buffers", ("logcat", "-b", "all", "-g")),
                ):
                    record(f"failure_{suffix}", *command)
            diagnostics("final")
            pid = record("final_pid", "shell", "pidof", PACKAGE)
            if (sample := pid_sample(pid)) is not None:
                observed_pids.append(sample)
            if failure_diagnostic:
                report["snapshots"].append(screenshot("failure", 0))
    finally:
        if stream_entry:
            stream_entry["stopped_by_collector"] = bool(stream and stream.poll() is None)
            if stream:
                if stream.poll() is None:
                    stream.terminate()
                try:
                    stream.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    stream.kill()
                    stream.wait(timeout=10)
                    stream_entry["timed_out"] = True
                stream_entry["exit_code"] = stream.returncode
            for file in stream_files:
                file.close()
            for suffix in ("stdout", "stderr"):
                stream_entry[suffix] = (root / f"logcat-stream.{suffix}.txt").read_bytes().decode("utf-8", "replace")
            stream_entry["stopped_runner_utc"] = datetime.now(timezone.utc).isoformat()
            stream_entry["duration_seconds"] = round(time.monotonic() - stream_started, 3)
            report["commands"].append(stream_entry)
            record("final_logcat", "logcat", "-d", "-b", "all", "-v", "threadtime")
    logs = "\n".join(entry["stdout"] for entry in jni["commands"] if entry["name"] == "logcat")
    if stream_entry:
        logs += "\n" + stream_entry["stdout"]
    logs += "\n" + "\n".join(entry["stdout"] for entry in report["commands"] if entry["name"] == "final_logcat")
    history = process_history(logs, report["selected_pid"], observed_pids)
    report["process_history"] = history
    report["log_coverage"] = {
        "client_limit_scope": "At most one collector-started logcat client; guest internal log readers unchanged.",
        "gapless_launch_coverage_claimed": False,
        "selected_pid_start_observed": report["selected_pid"] in process_history(logs, None, [])["app_pids"],
        "segments": [
            {"kind": "core_cleared_buffer_snapshots", "report_file": "jni/report.json",
             "command_indices": [i for i, entry in enumerate(jni["commands"]) if entry["name"] == "logcat"]},
            {"kind": "post_verified_jni_stream", "report_file": "observation/report.json",
             "command_indices": [i for i, entry in enumerate(report["commands"]) if entry is stream_entry]},
            {"kind": "snapshot_after_stream_client_stop", "report_file": "observation/report.json",
             "command_indices": [i for i, entry in enumerate(report["commands"]) if entry["name"] == "final_logcat"]},
        ],
        "command_reference": "Referenced commands retain actual argv, exits, timeouts, UTC starts, durations and raw paths/hashes; the stream also retains stop UTC.",
    }
    report["observed_pid_samples"] = observed_pids
    report["window_end_runner_elapsed_seconds"] = round(time.monotonic() - collected_at, 3)
    incomplete = [entry["name"] for entry in report["commands"] if entry is not stream_entry
                  and (entry["exit_code"] != 0 or entry["timed_out"])]
    if not stream_entry or not stream_entry.get("stopped_by_collector") or stream_entry["timed_out"]:
        incomplete.append("continuous_logcat")
    if not report["log_coverage"]["selected_pid_start_observed"]:
        incomplete.append("selected_pid_start_event")
    if len(observed_pids) != expected_pid_samples:
        incomplete.append("pid_samples")
    if "error" in report["system_fullscreen_prompt"].get("after_screenshot", {}):
        incomplete.append("fullscreen_after_screenshot")
    if report["settings_back"]["status"] != "pending_visual":
        incomplete.append("settings_back_scenario")
    report["incomplete_commands"] = incomplete
    if jni["status"] == "fail" or any(history[key] for key in
            ("termination_observed", "crash_observed", "selected_pid_changed", "multiple_app_pids_observed")):
        report.update(status="fail", reason="Application failure, termination or selected-PID replacement observed; inspect raw history.")
    elif (jni["status"] != "pass" or verified["status"] != "pass" or incomplete
          or jni["scope"].get("native_sha256") != NATIVE_SHA256
          or len(report["snapshots"]) != len(OFFSETS) or any("error" in shot for shot in report["snapshots"])):
        report.update(status="unable", reason="Required JNI, startup/segmented log, diagnostics or screenshot evidence is incomplete.")
    else:
        report.update(status="pending_visual", reason="JNI and fixed Settings/Back evidence captured; actual scenes require visual review before UI acceptance.")
    runtime.save_report(report, root / "observation")
    write_manifest(root)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    probe = modes.add_parser("probe", help="capture fixed Settings/Back evidence after Android tutorial preparation")
    probe.add_argument("--apk", type=Path, required=True)
    probe.add_argument("--serial", required=True)
    probe.add_argument("--adb", default="adb")
    probe.add_argument("--output", type=Path, required=True)
    preparation = modes.add_parser("prepare", help="record a fixed guest boot-age condition before app collection")
    preparation.add_argument("--serial", required=True)
    preparation.add_argument("--adb", default="adb")
    preparation.add_argument("--output", type=Path, required=True)
    verify = modes.add_parser("verify", help="check saved hashes and JNI evidence, without ADB")
    verify.add_argument("--output", type=Path, required=True)
    verify.add_argument("--apk", type=Path, required=True)
    args = parser.parse_args()
    if args.mode in ("probe", "prepare"):
        if args.output.exists() or not re.fullmatch(r"emulator-\d+", args.serial):
            parser.error("Select an emulator serial and a new output directory; no device commands were run")
        report = prepare(args) if args.mode == "prepare" else collect(args)
    else:
        try:
            verify_manifest(args.output.resolve())
            report = json.loads((args.output / "observation/report.json").read_text(encoding="utf-8"))
            jni = runtime.verify_report(args.output / "jni/report.json", args.apk.resolve())
            if (report["schema"] != SCHEMA or report["status"] not in ("pending_visual", "fail", "unable")
                    or jni["status"] != report["jni_verification_status"] or runtime.sha256(args.apk) != APK_SHA256):
                raise ValueError("Probe schema or JNI verification differs.")
            if any(value is not False for value in report["boundaries"].values()) or report["visual_status"] != "pending":
                raise ValueError("Probe cannot establish visual or expanded acceptance.")
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(json.dumps({"status": "unable", "reason": str(error)}))
            return 2
    print(json.dumps({key: report[key] for key in ("schema", "status", "reason", "visual_status") if key in report}, indent=2))
    return {"condition_met": 0, "pending_visual": 0, "fail": 1, "unable": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
