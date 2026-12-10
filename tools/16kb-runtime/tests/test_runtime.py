"""Protocol tests with simulated ADB transport; these are not device evidence."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

SCRIPT = Path(__file__).resolve().parents[1] / "runtime.py"
runtime = None
if SCRIPT.exists():
    spec = importlib.util.spec_from_file_location("runtime16kb", SCRIPT)
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(runtime, "16 KB runtime collector does not exist yet")
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.apk = (self.root / "input.apk").resolve()
        with zipfile.ZipFile(self.apk, "w") as archive:
            archive.writestr("lib/x86_64/libhello-jnicallback.so", b"synthetic unit-test input")
        self.args = SimpleNamespace(
            apk=self.apk, expected_sha256=runtime.sha256(self.apk), serial="emulator-5554",
            adb="adb", image_id="system-images;android-35;google_apis_ps16k;x86_64",
            component="com.example.hellojnicallback/.MainActivity",
            library="libhello-jnicallback.so", probe_log_tag="JniHandler",
            probe_log_message="Native Msg: TickerThread status: start ticking ...",
            probe_timeout=0.01, command_timeout=1,
        )
        self.calls = []

    def transport(self, **changes):
        outputs = {
            "state": (0, "device\n"), "page_size": (0, "16384\n"),
            "qemu": (0, "1\n"), "os_release": (0, "15\n"),
            "api_level": (0, "35\n"), "abi": (0, "x86_64\n"),
            "fingerprint": (0, "unit-test/fingerprint\n"),
            "avd_name": (0, "test16k\nOK\n"), "install": (0, "Success\n"),
            "installed_path": (0, "package:/data/app/unit-test/base.apk\n"),
            "installed_hash": (0, self.args.expected_sha256 + "  /data/app/unit-test/base.apk\n"),
            "installed_abi": (0, "    primaryCpuAbi=x86_64\n    secondaryCpuAbi=x86\n"),
            "force_stop": (0, ""), "clear_logcat": (0, ""),
            "launch": (0, "Status: ok\nActivity: com.example.hellojnicallback/.MainActivity\n"),
            "pid": (0, "1234\n"), "final_pid": (0, "1234\n"),
            "logcat": (0, "12-09 10:00:00.123  1234  1235 I JniHandler: "
                       + self.args.probe_log_message + "\n"),
        }
        outputs.update(changes)

        def execute(name, argv, timeout):
            self.calls.append((name, argv))
            code, stdout, *stderr = outputs[name]
            return {"name": name, "argv": list(argv), "exit_code": code,
                    "stdout": stdout, "stderr": stderr[0] if stderr else "", "timed_out": False}
        return execute

    def collect(self, **changes):
        with patch("time.sleep"):
            return runtime.collect(self.args, self.transport(**changes))

    def test_selected_jni_path_can_pass_on_16kb_emulator(self):
        report = self.collect()
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["environment"]["type"], "emulator")
        self.assertEqual(report["environment"]["page_size"], 16384)
        self.assertFalse(report["boundaries"]["device_verified"])
        self.assertFalse(report["boundaries"]["all_native_libraries_loaded"])
        self.assertEqual(report["scope"]["pid"], "1234")
        self.assertEqual(report["artifact"]["sha256_before"], report["artifact"]["sha256_after"])
        for _, argv in self.calls:
            self.assertEqual(argv[:3], ["adb", "-s", "emulator-5554"])

    def test_verify_cli_preserves_unicode_on_gbk_stdout(self):
        self.args.probe_log_message += " \U0001f512"
        report = self.collect()
        destination = self.root / "unicode"
        runtime.save_report(report, destination)
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "verify", "--report", str(destination / "report.json"),
             "--apk", str(self.apk)],
            env={**os.environ, "PYTHONIOENCODING": "gbk"}, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout.decode("gbk")), report)

    def test_4kb_environment_is_unable_without_installing(self):
        report = self.collect(page_size=(0, "4096\n"))
        self.assertEqual(report["status"], "unable")
        self.assertNotIn("install", [name for name, _ in self.calls])

    def test_test_only_apk_is_explicitly_accepted_on_observed_emulator(self):
        execute = self.transport()
        def test_only(name, argv, timeout):
            entry = execute(name, argv, timeout)
            if name == "install" and "-t" not in argv[3:]:
                entry.update(exit_code=1, stdout="Performing Streamed Install\n",
                             stderr="Failure [INSTALL_FAILED_TEST_ONLY: Failed to install test-only apk. Did you forget to add -t?]\n")
            return entry
        report = runtime.collect(self.args, test_only)
        self.assertEqual(report["status"], "pass", report["reason"])
        installed = next(entry for entry in report["commands"] if entry["name"] == "install")
        self.assertEqual(installed["argv"], ["adb", "-s", "emulator-5554", "install", "-r", "-t", str(self.apk)])

    def test_hash_mismatch_is_unable_before_any_adb(self):
        self.args.expected_sha256 = "0" * 64
        report = self.collect()
        self.assertEqual(report["status"], "unable")
        self.assertEqual(self.calls, [])

    def test_physical_serial_is_refused_before_any_adb(self):
        self.args.serial = "physical-serial"
        self.assertEqual(self.collect()["status"], "unable")
        self.assertEqual(self.calls, [])

    def test_non_qemu_environment_is_unable(self):
        self.assertEqual(self.collect(qemu=(0, "0\n"))["status"], "unable")

    def test_missing_target_abi_is_unable(self):
        self.assertEqual(self.collect(abi=(0, "arm64-v8a\n"))["status"], "unable")
        self.assertNotIn("install", [name for name, _ in self.calls])

    def test_installed_package_must_match_input_apk(self):
        report = self.collect(installed_hash=(0, "0" * 64 + "  /data/app/unit-test/base.apk\n"))
        self.assertEqual(report["status"], "unable")
        self.assertNotIn("launch", [name for name, _ in self.calls])

    def test_installed_abi_must_match_environment(self):
        for output in ("    primaryCpuAbi=x86\n", "", "    primaryCpuAbi=null\n",
                       "    primaryCpuAbi=x86_64\n    primaryCpuAbi=x86_64\n"):
            with self.subTest(output=output):
                self.calls.clear()
                report = self.collect(installed_abi=(0, output))
                self.assertEqual(report["status"], "unable")
                self.assertNotIn("launch", [name for name, _ in self.calls])

    def test_saved_pass_records_installed_abi(self):
        report = self.collect()
        self.assertEqual(report["scope"].get("app_abi"), "x86_64")
        entry = next(item for item in report["commands"] if item["name"] == "installed_abi")
        entry["stdout"] = "    primaryCpuAbi=x86\n"
        destination = self.root / "wrong-installed-abi"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_unknown_package_path_is_unable(self):
        self.assertEqual(self.collect(installed_path=(0, ""))["status"], "unable")

    def test_install_failure_is_fail(self):
        self.assertEqual(self.collect(install=(1, "Failure [INSTALL_FAILED_INVALID_APK]\n"))["status"], "fail")

    def test_test_only_install_failure_is_retained_without_launch(self):
        error = "Failure [INSTALL_FAILED_TEST_ONLY: Failed to install test-only apk. Did you forget to add -t?]\n"
        report = self.collect(install=(1, "Performing Streamed Install\n", error))
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["commands"][-1]["stderr"], error)
        self.assertNotIn("launch", [name for name, _ in self.calls])

    def test_unsupported_install_is_unable(self):
        self.assertEqual(self.collect(install=(1, "Failure [INSTALL_FAILED_NO_MATCHING_ABIS]\n"))["status"], "unable")

    def test_install_without_confirmation_is_unable(self):
        self.assertEqual(self.collect(install=(0, "Performing Streamed Install\n"))["status"], "unable")

    def test_install_transport_disconnection_is_unable(self):
        self.assertEqual(self.collect(install=(1, "adb: error: device offline\n"))["status"], "unable")

    def test_launch_without_confirmation_or_error_is_unable(self):
        self.assertEqual(self.collect(launch=(0, "Starting: Intent ...\n"))["status"], "unable")

    def test_shell_success_without_launch_status_is_fail(self):
        self.assertEqual(self.collect(launch=(0, "Error: Activity class does not exist.\n"))["status"], "fail")

    def test_marker_from_other_process_is_unable(self):
        report = self.collect(logcat=(0, "12-09 10:00:00.123  9999  9999 I JniHandler: "
                                    + self.args.probe_log_message + "\n"))
        self.assertEqual(report["status"], "unable")

    def test_marker_from_other_tag_is_unable(self):
        report = self.collect(logcat=(0, "12-09 10:00:00.123  1234  1235 I Other: "
                                    + self.args.probe_log_message + "\n"))
        self.assertEqual(report["status"], "unable")

    def test_crash_is_fail_even_if_marker_appears(self):
        output = ("12-09 10:00:00.123  1234  1235 I JniHandler: " + self.args.probe_log_message
                  + "\n12-09 10:00:00.124  1234  1235 E AndroidRuntime: FATAL EXCEPTION: main\n")
        self.assertEqual(self.collect(logcat=(0, output))["status"], "fail")

    def test_pid_missing_after_marker_is_unable(self):
        self.assertEqual(self.collect(final_pid=(1, ""))["status"], "unable")

    def test_pid_unavailable_or_ambiguous_is_unable(self):
        for name in ("pid", "final_pid"):
            for result in ((1, "", "adb: error: device offline\n"), (0, "1234 5678\n"), (0, "")):
                with self.subTest(step=name, result=result):
                    report = self.collect(**{name: result})
                    self.assertEqual(report["status"], "unable")
                    self.assertEqual(report["commands"][-1]["name"], name)
                    self.assertEqual(report["commands"][-1]["stderr"], result[2] if len(result) == 3 else "")

    def test_saved_fail_cannot_infer_app_exit_from_pid_transport_error(self):
        report = self.collect(pid=(1, "", "adb: error: device offline\n"))
        report["status"] = "fail"
        destination = self.root / "pid-transport-labelled-fail"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_saved_fail_cannot_infer_app_exit_from_changed_final_pid(self):
        report = self.collect(final_pid=(0, "5678\n"))
        report["status"] = "fail"
        destination = self.root / "changed-pid-labelled-fail"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_saved_known_pid_crash_remains_fail(self):
        report = self.collect(logcat=(0, "12-09 10:00:00.124  1234  1235 E AndroidRuntime: FATAL EXCEPTION: main\n"))
        destination = self.root / "known-pid-crash"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "fail")

    def test_transport_timeout_is_unable_and_retains_output(self):
        execute = self.transport()
        def timeout(name, argv, seconds):
            entry = execute(name, argv, seconds)
            if name == "install":
                entry.update(exit_code=None, timed_out=True, stdout="partial install output")
            return entry
        report = runtime.collect(self.args, timeout)
        self.assertEqual(report["status"], "unable")
        self.assertTrue(report["commands"][-1]["timed_out"])
        self.assertEqual(report["commands"][-1]["stdout"], "partial install output")

    def test_launch_failure_is_retained_if_log_capture_times_out(self):
        execute = self.transport(launch=(1, "Error: Activity launch failed.\n"))
        def timeout(name, argv, seconds):
            entry = execute(name, argv, seconds)
            if name == "logcat":
                entry.update(exit_code=None, timed_out=True)
            return entry
        self.assertEqual(runtime.collect(self.args, timeout)["status"], "fail")

    def test_mutated_input_after_install_is_unable(self):
        execute = self.transport()
        def mutate(name, argv, seconds):
            entry = execute(name, argv, seconds)
            if name == "install":
                self.apk.write_bytes(b"changed during operation")
            return entry
        report = runtime.collect(self.args, mutate)
        self.assertEqual(report["status"], "unable")
        self.assertNotEqual(report["artifact"]["sha256_before"], report["artifact"]["sha256_after"])

    def test_command_metacharacters_are_refused(self):
        self.args.component = "com.example.hellojnicallback/.MainActivity;touch /x"
        self.assertEqual(self.collect()["status"], "unable")
        self.assertEqual(self.calls, [])

    def test_saved_evidence_is_hash_bound_and_preserves_boundaries(self):
        report = self.collect()
        destination = self.root / "evidence"
        runtime.save_report(report, destination)
        result = runtime.verify_report(destination / "report.json", self.apk)
        self.assertEqual(result["status"], "pass")
        self.assertFalse(result["boundaries"]["device_verified"])
        self.apk.write_bytes(b"different APK")
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_tampered_raw_log_is_rejected(self):
        destination = self.root / "evidence"
        runtime.save_report(self.collect(), destination)
        next(destination.glob("*.stdout.txt")).write_text("tampered", encoding="utf-8")
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_external_pass_without_recorded_steps_is_rejected(self):
        destination = self.root / "evidence"
        report = self.collect()
        report["commands"] = []
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_saved_pass_cannot_omit_boundaries(self):
        report = self.collect()
        report["boundaries"] = {}
        destination = self.root / "missing-boundaries"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_saved_pass_must_match_observed_abi(self):
        report = self.collect()
        report["environment"]["abi"] = "arm64-v8a"
        destination = self.root / "wrong-abi"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_saved_pass_must_record_correct_adb_commands(self):
        report = self.collect()
        report["commands"][0]["argv"] = ["echo", "device"]
        destination = self.root / "wrong-command"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_saved_pass_accepts_explicit_test_only_install(self):
        report = self.collect()
        installed = next(entry for entry in report["commands"] if entry["name"] == "install")
        installed["argv"] = ["adb", "-s", "emulator-5554", "install", "-r", "-t", str(self.apk)]
        destination = self.root / "test-only-install"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "pass")

    def test_saved_pass_requires_exact_test_only_install_command(self):
        for tail in (["install", "-r", str(self.apk)],
                     ["install", "-r", "-t", "-d", str(self.apk)],
                     ["install", "-r", "-t", str(self.root / "other.apk")]):
            with self.subTest(tail=tail):
                report = self.collect()
                installed = next(entry for entry in report["commands"] if entry["name"] == "install")
                installed["argv"] = ["adb", "-s", "emulator-5554", *tail]
                destination = self.root / str(len(tail)) / Path(tail[-1]).stem
                runtime.save_report(report, destination)
                self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_saved_pass_cannot_include_an_observed_crash(self):
        report = self.collect()
        entry = next(item for item in report["commands"] if item["name"] == "logcat")
        entry["stdout"] += "12-09 10:00:00.124  1234  1235 E AndroidRuntime: FATAL EXCEPTION: main\n"
        destination = self.root / "crash-pass"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_saved_pass_cannot_clear_logs_after_launch(self):
        report = self.collect()
        names = [item["name"] for item in report["commands"]]
        left, right = names.index("launch"), names.index("clear_logcat")
        report["commands"][left], report["commands"][right] = report["commands"][right], report["commands"][left]
        destination = self.root / "reordered-pass"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_external_unable_cannot_expand_device_boundaries(self):
        report = self.collect(page_size=(0, "4096\n"))
        report["boundaries"]["device_verified"] = True
        destination = self.root / "false-device-boundary"
        runtime.save_report(report, destination)
        checked = runtime.verify_report(destination / "report.json", self.apk)
        self.assertFalse(checked["boundaries"]["device_verified"])

    def test_external_fail_requires_an_observed_application_failure(self):
        report = self.collect()
        report["status"] = "fail"
        report["commands"] = []
        destination = self.root / "unobserved-failure"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_external_fail_cannot_relabel_unsupported_install(self):
        report = self.collect(install=(1, "Failure [INSTALL_FAILED_NO_MATCHING_ABIS]\n"))
        report["status"] = "fail"
        destination = self.root / "unsupported-relabelled"
        runtime.save_report(report, destination)
        self.assertEqual(runtime.verify_report(destination / "report.json", self.apk)["status"], "unable")

    def test_timeout_subprocess_keeps_partial_streams(self):
        import subprocess
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(
                ["fake"], 1, output=b"partial out", stderr=b"partial error")):
            entry = runtime.run_command("unit-test", ["fake"], 1)
        self.assertTrue(entry["timed_out"])
        self.assertIsNone(entry["exit_code"])
        self.assertEqual(entry["stdout"], "partial out")
        self.assertEqual(entry["stderr"], "partial error")


if __name__ == "__main__":
    unittest.main()
