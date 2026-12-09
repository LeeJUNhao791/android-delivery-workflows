"""Collect hash-bound evidence for one selected JNI path on a 16 KB emulator."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile

SCHEMA = "android-16kb-runtime/v1"
EXITS = {"pass": 0, "fail": 1, "unable": 2}
COMPONENT = r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+/\.?[A-Za-z][A-Za-z0-9_.$]*"
LOG_LINE = re.compile(
    r"^\d\d-\d\d \d\d:\d\d:\d\d\.\d+\s+(\d+)\s+\d+\s+[VDIWEF]\s+([^:]+):\s?(.*)$"
)
PRIMARY_ABI = re.compile(r"^[ \t]*primaryCpuAbi=([^\s]+)[ \t\r]*$", re.MULTILINE)
BOUNDARIES = ("device_verified", "physical_device_verified", "all_native_libraries_loaded", "static_report_modified")
UNSUPPORTED_INSTALL = ("INSTALL_FAILED_NO_MATCHING_ABIS", "INSTALL_FAILED_OLDER_SDK", "INSTALL_FAILED_CPU_ABI_INCOMPATIBLE")


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run_command(name, argv, timeout):
    entry = {"name": name, "argv": list(argv), "exit_code": None, "stdout": "", "stderr": "",
             "timed_out": False, "started_at": datetime.now(timezone.utc).isoformat()}
    started = time.monotonic()
    try:
        result = subprocess.run(argv, capture_output=True, timeout=timeout, check=False)
        entry.update(exit_code=result.returncode, stdout=result.stdout.decode("utf-8", "replace"),
                     stderr=result.stderr.decode("utf-8", "replace"))
    except subprocess.TimeoutExpired as error:
        entry.update(timed_out=True, stdout=(error.stdout or b"").decode("utf-8", "replace"),
                     stderr=(error.stderr or b"").decode("utf-8", "replace"))
    except OSError as error:
        entry["error"] = str(error)
    entry["duration_seconds"] = round(time.monotonic() - started, 3)
    return entry


class Stopped(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason


def selected_logs(output, pid):
    return [(match[2].strip(), match[3].strip()) for line in output.splitlines()
            if (match := LOG_LINE.match(line)) and match[1] == pid]


def install_status(entry):
    output = entry["stdout"] + entry["stderr"]
    if entry["timed_out"] or entry["exit_code"] is None or any(code in output for code in UNSUPPORTED_INSTALL):
        return "unable"
    if re.search(r"Failure\s*\[(?:INSTALL_FAILED|INSTALL_PARSE_FAILED)_[A-Z0-9_]+", output):
        return "fail"
    return "pass" if entry["exit_code"] == 0 and "Success" in entry["stdout"].splitlines() else "unable"


def launch_status(entry):
    if entry["timed_out"] or entry["exit_code"] is None:
        return "unable"
    if any(marker in entry["stdout"] + entry["stderr"] for marker in ("Error:", "Exception", "Permission Denial")):
        return "fail"
    return "pass" if entry["exit_code"] == 0 and "Status: ok" in entry["stdout"].splitlines() else "unable"


def collect(args, execute=run_command):
    apk = args.apk.resolve()
    report = {
        "schema": SCHEMA, "status": "unable", "reason": "Collection has not completed.",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "artifact": {"path": str(apk), "expected_sha256": args.expected_sha256.lower(),
                     "sha256_before": None, "sha256_after": None, "installed_sha256": None},
        "environment": {"type": "unverified", "serial": args.serial,
                        "image_id": args.image_id, "image_id_source": "operator_declared"},
        "scope": {"component": args.component, "native_library": args.library,
                  "app_abi": None,
                  "log_tag": args.probe_log_tag, "log_message": args.probe_log_message,
                  "meaning": "Caller-reviewed selected JNI log event in the launched app process."},
        "boundaries": {"device_verified": False, "physical_device_verified": False,
                       "all_native_libraries_loaded": False, "static_report_modified": False},
        "commands": [],
    }

    def step(name, *tail):
        entry = execute(name, [args.adb, "-s", args.serial, *tail], args.command_timeout)
        report["commands"].append(entry)
        if entry["timed_out"] or entry["exit_code"] is None:
            raise Stopped("unable", f"{name}: command timed out or transport could not execute.")
        return entry

    def require(entry, predicate, reason, status="unable"):
        if entry["exit_code"] != 0 or not predicate(entry["stdout"]):
            raise Stopped(status, reason)

    try:
        if not re.fullmatch(r"emulator-\d+", args.serial):
            raise Stopped("unable", "Only an explicitly selected emulator serial is supported.")
        if not re.fullmatch(COMPONENT, args.component):
            raise Stopped("unable", "Invalid Android component.")
        if not re.fullmatch(r"[A-Za-z0-9_.+-]+\.so", args.library):
            raise Stopped("unable", "Select one native library basename.")
        if not args.probe_log_tag.strip() or not args.probe_log_message.strip():
            raise Stopped("unable", "A caller-reviewed JNI log tag and message are required.")
        if args.probe_timeout <= 0 or args.command_timeout <= 0:
            raise Stopped("unable", "Timeouts must be positive.")
        report["artifact"]["sha256_before"] = sha256(apk)
        if report["artifact"]["sha256_before"] != args.expected_sha256.lower():
            raise Stopped("unable", "Input APK SHA-256 differs from the expected build artifact.")
        require(step("state", "get-state"), lambda out: out.strip() == "device", "ADB target is unavailable.")
        require(step("qemu", "shell", "getprop", "ro.kernel.qemu"), lambda out: out.strip() == "1",
                "Target is not an observed emulator.")
        report["environment"]["type"] = "emulator"
        page = step("page_size", "shell", "getconf", "PAGE_SIZE")
        if page["exit_code"] == 0 and page["stdout"].strip().isdigit():
            report["environment"]["page_size"] = int(page["stdout"].strip())
        require(page, lambda out: out.strip() == "16384", "Observed PAGE_SIZE is not 16384.")
        for key, prop in (("os_release", "ro.build.version.release"), ("api_level", "ro.build.version.sdk"),
                          ("abi", "ro.product.cpu.abi"), ("fingerprint", "ro.build.fingerprint")):
            entry = step(key, "shell", "getprop", prop)
            require(entry, lambda out: bool(out.strip()), f"Missing observed environment field: {key}.")
            report["environment"][key] = entry["stdout"].strip()
        avd = step("avd_name", "emu", "avd", "name")
        require(avd, lambda out: bool(out.strip()), "Cannot observe the emulator AVD name.")
        report["environment"]["avd_name_output"] = avd["stdout"]
        abi = report["environment"]["abi"]
        member = f"lib/{abi}/{args.library}"
        with zipfile.ZipFile(apk) as archive:
            if member not in archive.namelist() or abi not in ("x86_64", "arm64-v8a"):
                raise Stopped("unable", "Selected native library is unavailable for the emulator ABI.")
            report["scope"].update(native_entry=member, native_sha256=hashlib.sha256(archive.read(member)).hexdigest())
        installed = step("install", "install", "-r", str(apk))
        if install_status(installed) != "pass":
            raise Stopped(install_status(installed), "APK installation failed or could not be confirmed; inspect the raw command.")
        package = args.component.split("/", 1)[0]
        paths = step("installed_path", "shell", "pm", "path", package)
        require(paths, lambda out: bool(re.fullmatch(r"package:/[A-Za-z0-9_./=+~\-]+\.apk\s*", out)),
                "Expected one installed base APK; absent packages and split APKs are unsupported.")
        remote_path = paths["stdout"].strip().removeprefix("package:")
        digest = step("installed_hash", "shell", "sha256sum", remote_path)
        require(digest, lambda out: bool(re.fullmatch(r"[a-fA-F0-9]{64}\s+" + re.escape(remote_path) + r"\s*", out)),
                "Unable to hash the installed package's base APK.")
        report["artifact"]["installed_sha256"] = digest["stdout"].split()[0].lower()
        if report["artifact"]["installed_sha256"] != report["artifact"]["sha256_before"]:
            raise Stopped("unable", "Installed package bytes differ from the input APK.")
        app_abi = step("installed_abi", "shell", "dumpsys", "package", package)
        observed_abis = PRIMARY_ABI.findall(app_abi["stdout"])
        report["scope"]["app_abi"] = observed_abis[0] if len(observed_abis) == 1 else None
        require(app_abi, lambda out: len(observed_abis) == 1 and observed_abis[0] == abi
                and observed_abis[0] in ("x86_64", "arm64-v8a"),
                "Installed app ABI is missing, ambiguous, unsupported or differs from the selected native entry.")
        require(step("force_stop", "shell", "am", "force-stop", package), lambda out: True, "Cannot stop the previous app process.")
        require(step("clear_logcat", "logcat", "-b", "all", "-c"), lambda out: True, "Cannot clear historical emulator logs.")
        launched = step("launch", "shell", "am", "start", "-W", "-n", args.component)
        # Capture startup/crash output even when Activity Manager reports failure.
        if launch_status(launched) != "pass":
            try:
                step("logcat", "logcat", "-d", "-b", "all", "-v", "threadtime")
            except Stopped:
                pass
            raise Stopped(launch_status(launched), "Activity launch failed or could not be confirmed; inspect the raw command.")
        logs = step("logcat", "logcat", "-d", "-b", "all", "-v", "threadtime")
        pid = step("pid", "shell", "pidof", package)
        require(pid, lambda out: bool(re.fullmatch(r"\d+\s*", out)), "Launched app process is absent or ambiguous.", "fail")
        report["scope"]["pid"] = pid["stdout"].strip()
        deadline = time.monotonic() + args.probe_timeout
        while True:
            require(logs, lambda out: True, "Cannot capture runtime logcat.")
            events = selected_logs(logs["stdout"], report["scope"]["pid"])
            if any((tag == "AndroidRuntime" and "FATAL EXCEPTION" in msg)
                   or (tag == "libc" and "Fatal signal" in msg) for tag, msg in events):
                raise Stopped("fail", "The selected app process emitted a startup crash.")
            if (args.probe_log_tag, args.probe_log_message) in events:
                final = step("final_pid", "shell", "pidof", package)
                require(final, lambda out: out.strip() == report["scope"]["pid"],
                        "The selected process exited or changed after the JNI event.", "fail")
                report.update(status="pass", reason="Selected JNI event observed in the installed APK's app process on a 16384-byte-page emulator.")
                break
            if time.monotonic() >= deadline:
                raise Stopped("unable", "Selected JNI event was not observed before the probe deadline.")
            time.sleep(min(1, args.probe_timeout))
            logs = step("logcat", "logcat", "-d", "-b", "all", "-v", "threadtime")
    except Stopped as stopped:
        report.update(status=stopped.status, reason=stopped.reason)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        report.update(status="unable", reason=str(error))
    finally:
        try:
            report["artifact"]["sha256_after"] = sha256(apk)
        except OSError:
            pass
        if report["artifact"]["sha256_after"] != report["artifact"]["sha256_before"]:
            report.update(status="unable", reason="Input APK changed or disappeared during collection.")
    return report


def save_report(report, destination):
    destination.mkdir(parents=True, exist_ok=False)
    for index, entry in enumerate(report["commands"]):
        for stream in ("stdout", "stderr"):
            name = f"{index:03}_{entry['name']}.{stream}.txt"
            path = destination / name
            path.write_bytes(entry[stream].encode("utf-8"))
            entry[stream + "_file"] = name
            entry[stream + "_sha256"] = sha256(path)
    (destination / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def verify_report(path, apk):
    """Check consistency of supplied evidence; this does not authenticate its author."""
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["schema"] != SCHEMA or report["status"] not in EXITS:
            raise ValueError("Unsupported runtime evidence schema or status.")
        if any(report["boundaries"][key] is not False for key in BOUNDARIES):
            raise ValueError("Runtime evidence cannot expand device or all-library boundaries.")
        digest = sha256(apk)
        if any(report["artifact"][field] != digest for field in ("expected_sha256", "sha256_before", "sha256_after")):
            raise ValueError("Runtime report does not match this APK's SHA-256.")
        for entry in report["commands"]:
            for stream in ("stdout", "stderr"):
                name = entry[stream + "_file"]
                if not re.fullmatch(r"\d{3}_[a-z_]+\." + stream + r"\.txt", name):
                    raise ValueError("Invalid raw evidence filename.")
                raw = path.parent / name
                if sha256(raw) != entry[stream + "_sha256"] or raw.read_bytes() != entry[stream].encode("utf-8"):
                    raise ValueError("Raw command evidence differs from the report.")
        if report["status"] == "fail":
            commands = {entry["name"]: entry for entry in report["commands"]}
            if (report["environment"]["type"] != "emulator" or report["environment"]["page_size"] != 16384
                    or commands["qemu"]["stdout"].strip() != "1" or commands["page_size"]["stdout"].strip() != "16384"):
                raise ValueError("FAIL lacks the observed 16 KB emulator environment.")
            failures = [install_status(commands["install"]) == "fail"]
            if "launch" in commands:
                failures.append(launch_status(commands["launch"]) == "fail")
            for name in ("pid", "final_pid"):
                if name in commands and not commands[name]["timed_out"] and commands[name]["exit_code"] is not None:
                    failures.append(not commands[name]["stdout"].strip() or (
                        name == "final_pid" and commands[name]["stdout"].strip() != report["scope"]["pid"]))
            for entry in report["commands"]:
                if entry["name"] == "logcat" and report["scope"].get("pid"):
                    failures.append(any((tag == "AndroidRuntime" and "FATAL EXCEPTION" in msg)
                                        or (tag == "libc" and "Fatal signal" in msg)
                                        for tag, msg in selected_logs(entry["stdout"], report["scope"]["pid"])))
            if not any(failures):
                raise ValueError("FAIL lacks an observed application failure; unavailable evidence is unable.")
        if report["status"] == "pass":
            commands = {entry["name"]: entry for entry in report["commands"]}
            required = {"state", "qemu", "page_size", "os_release", "api_level", "abi", "fingerprint", "avd_name",
                        "install", "installed_path", "installed_hash", "installed_abi", "force_stop", "clear_logcat", "launch", "pid", "logcat", "final_pid"}
            if not required.issubset(commands) or any(entry["exit_code"] != 0 or entry["timed_out"] for entry in report["commands"]):
                raise ValueError("PASS lacks successful recorded runtime steps.")
            env, scope = report["environment"], report["scope"]
            if not re.fullmatch(COMPONENT, scope["component"]) or not re.fullmatch(r"\d+", scope["pid"]):
                raise ValueError("Invalid recorded component or process ID.")
            package = scope["component"].split("/", 1)[0]
            remote_path = commands["installed_path"]["stdout"].strip().removeprefix("package:")
            expected = {
                "state": ["get-state"], "qemu": ["shell", "getprop", "ro.kernel.qemu"],
                "page_size": ["shell", "getconf", "PAGE_SIZE"], "avd_name": ["emu", "avd", "name"],
                "install": ["install", "-r", report["artifact"]["path"]],
                "installed_path": ["shell", "pm", "path", package],
                "installed_hash": ["shell", "sha256sum", remote_path],
                "installed_abi": ["shell", "dumpsys", "package", package],
                "force_stop": ["shell", "am", "force-stop", package], "clear_logcat": ["logcat", "-b", "all", "-c"],
                "launch": ["shell", "am", "start", "-W", "-n", scope["component"]],
                "pid": ["shell", "pidof", package], "final_pid": ["shell", "pidof", package],
                "logcat": ["logcat", "-d", "-b", "all", "-v", "threadtime"],
            }
            for key, prop in (("os_release", "ro.build.version.release"), ("api_level", "ro.build.version.sdk"),
                              ("abi", "ro.product.cpu.abi"), ("fingerprint", "ro.build.fingerprint")):
                expected[key] = ["shell", "getprop", prop]
                if not env[key] or env[key] != commands[key]["stdout"].strip():
                    raise ValueError("Environment metadata differs from its raw observation.")
            prefix = commands["state"]["argv"][:3]
            if prefix[1:] != ["-s", env["serial"]] or any(
                    entry["name"] not in expected or entry["argv"] != prefix + expected[entry["name"]]
                    for entry in report["commands"]):
                raise ValueError("Recorded command does not match its runtime step or selected serial.")
            names = [entry["name"] for entry in report["commands"]]
            order = ["install", "installed_path", "installed_hash", "installed_abi", "force_stop", "clear_logcat", "launch", "pid", "final_pid"]
            indices = [names.index(name) for name in order]
            if indices != sorted(indices) or any(names.count(name) != 1 for name in required - {"logcat"}):
                raise ValueError("Runtime steps are duplicated or out of order.")
            if not names.index("launch") < names.index("logcat") < names.index("final_pid"):
                raise ValueError("Runtime log was not captured between launch and final process check.")
            if (PRIMARY_ABI.findall(commands["installed_abi"]["stdout"]) != [scope["app_abi"]]
                    or scope["app_abi"] != env["abi"] or scope["app_abi"] not in ("x86_64", "arm64-v8a")):
                raise ValueError("Actual installed app ABI differs from the observed environment or selected native entry.")
            member = f"lib/{scope['app_abi']}/{scope['native_library']}"
            with zipfile.ZipFile(apk) as archive:
                if (env["abi"] not in ("x86_64", "arm64-v8a") or scope["native_entry"] != member
                        or hashlib.sha256(archive.read(member)).hexdigest() != scope["native_sha256"]):
                    raise ValueError("Selected native entry differs from the APK and observed ABI.")
            events = selected_logs(commands["logcat"]["stdout"], scope["pid"])
            if any((tag == "AndroidRuntime" and "FATAL EXCEPTION" in msg)
                   or (tag == "libc" and "Fatal signal" in msg) for tag, msg in events):
                raise ValueError("PASS contains an observed app-process crash.")
            if (env["type"] != "emulator" or env["page_size"] != 16384
                    or not env["image_id"] or env["image_id_source"] != "operator_declared"
                    or not re.fullmatch(r"emulator-\d+", env["serial"])
                    or commands["qemu"]["stdout"].strip() != "1" or commands["page_size"]["stdout"].strip() != "16384"
                    or report["artifact"]["installed_sha256"] != digest
                    or commands["installed_hash"]["stdout"].split()[0].lower() != digest
                    or "Success" not in commands["install"]["stdout"].splitlines()
                    or "Status: ok" not in commands["launch"]["stdout"].splitlines()
                    or commands["pid"]["stdout"].strip() != scope["pid"]
                    or commands["final_pid"]["stdout"].strip() != scope["pid"]
                    or (scope["log_tag"], scope["log_message"]) not in selected_logs(commands["logcat"]["stdout"], scope["pid"])
                    or any(report["boundaries"][key] is not False for key in BOUNDARIES)):
                raise ValueError("PASS environment, installed identity, selected event or scope is inconsistent.")
        return report
    except (OSError, ValueError, KeyError, TypeError, IndexError, zipfile.BadZipFile) as error:
        return {"schema": SCHEMA, "status": "unable", "reason": f"Rejected runtime evidence: {error}",
                "boundaries": {"device_verified": False}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    run = modes.add_parser("run", help="install and run on an explicitly selected disposable emulator")
    run.add_argument("--apk", type=Path, required=True)
    run.add_argument("--expected-sha256", required=True)
    run.add_argument("--serial", required=True)
    run.add_argument("--adb", default="adb")
    run.add_argument("--image-id", required=True, help="operator-declared SDK system image package ID")
    run.add_argument("--component", required=True)
    run.add_argument("--library", required=True)
    run.add_argument("--probe-log-tag", required=True)
    run.add_argument("--probe-log-message", required=True)
    run.add_argument("--probe-timeout", type=float, default=15)
    run.add_argument("--command-timeout", type=float, default=120)
    run.add_argument("--output", type=Path, required=True, help="new evidence directory; existing evidence is never overwritten")
    verify = modes.add_parser("verify", help="check an existing report and raw logs against an APK; does not use ADB")
    verify.add_argument("--report", type=Path, required=True)
    verify.add_argument("--apk", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "verify":
        report = verify_report(args.report.resolve(), args.apk.resolve())
    else:
        if args.output.exists():
            parser.error("--output must be a new directory; no device commands were run")
        report = collect(args)
        save_report(report, args.output.resolve())
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return EXITS[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
