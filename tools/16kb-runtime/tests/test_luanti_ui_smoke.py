"""Synthetic parser/storage tests; these are not Luanti or emulator observations."""

import importlib.util
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "luanti_ui_smoke.py"
sys.path.insert(0, str(SCRIPT.parent))
smoke = None
if SCRIPT.exists():
    spec = importlib.util.spec_from_file_location("luanti_ui_smoke", SCRIPT)
    smoke = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(smoke)


class LuantiSmokeTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(smoke, "Luanti UI probe does not exist yet")

    def test_earlier_cached_app_lmk_is_not_hidden_by_selected_pid(self):
        log = (
            "12-10 03:25:15.330   541   576 I ActivityManager: Start proc 2278:net.minetest.minetest/u0a207 for next-top-activity\n"
            "12-10 03:25:15.510   137   137 I lowmemorykiller: Kill 'net.minetest.minetest' (2278), uid 10207, oom_score_adj 905\n"
            "12-10 03:25:15.982   541   576 I ActivityManager: Start proc 2352:net.minetest.minetest/u0a207 for top-activity\n"
        )
        events = smoke.process_history(log, "2352", ["2352"])
        self.assertEqual(events["app_pids"], ["2278", "2352"])
        self.assertTrue(events["termination_observed"])
        self.assertFalse(events["selected_pid_changed"])
        self.assertTrue(events["multiple_app_pids_observed"])
        self.assertEqual(len(events["lines"]), 3)

    def test_crash_in_an_earlier_app_pid_is_detected(self):
        log = (
            "12-10 03:25:15.330   541   576 I am_proc_start: [0,2278,10207,net.minetest.minetest,next-top-activity,{}]\n"
            "12-10 03:25:15.510  2278  2290 F libc    : Fatal signal 11 (SIGSEGV)\n"
        )
        self.assertTrue(smoke.process_history(log, "2352", ["2352"])["crash_observed"])

    def test_unrelated_system_lmk_does_not_fail_app_history(self):
        log = "12-10 03:25:15.510   137   137 I lowmemorykiller: Kill 'com.android.localtransport' (2093)\n"
        events = smoke.process_history(log, "2352", ["2352"])
        self.assertFalse(events["termination_observed"])
        self.assertFalse(events["crash_observed"])

    def test_second_app_start_is_retained_even_without_a_death_line(self):
        log = "12-10 03:25:15.330   541   576 I ActivityManager: Start proc 2499:net.minetest.minetest/u0a207 for top-activity\n"
        self.assertTrue(smoke.process_history(log, "2352", ["2352"])["multiple_app_pids_observed"])

    def test_replacement_or_missing_pid_is_not_accepted_as_continuity(self):
        for observed in (["2352", "2499"], ["2352", ""], ["2352", "2352 2499"]):
            with self.subTest(observed=observed):
                self.assertTrue(smoke.process_history("", "2352", observed)["selected_pid_changed"])

    def test_pid_transport_failure_is_not_process_disappearance(self):
        entry = {"exit_code": 1, "stdout": "", "stderr": "error: device offline", "timed_out": False}
        self.assertIsNone(smoke.pid_sample(entry))

    def test_pid_sample_distinguishes_confirmed_absence_and_invalid_output(self):
        entry = {"exit_code": 1, "stdout": "", "stderr": "", "timed_out": False}
        self.assertEqual(smoke.pid_sample(entry), "")
        entry.update(exit_code=0, stdout="not a PID")
        self.assertIsNone(smoke.pid_sample(entry))

    def test_png_requires_a_positive_ihdr_size(self):
        png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 1920, 1080)
        self.assertEqual(smoke.png_size(png), [1920, 1080])
        for invalid in (b"not a screenshot", png[:20], png[:16] + b"\0" * 8):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    smoke.png_size(invalid)

    def test_manifest_rejects_changed_evidence(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "observation").mkdir()
            (root / "observation/report.json").write_text("{}", encoding="utf-8")
            (root / "screen.png").write_bytes(b"original synthetic image")
            smoke.write_manifest(root)
            smoke.verify_manifest(root)
            (root / "screen.png").write_bytes(b"changed synthetic image")
            with self.assertRaises(ValueError):
                smoke.verify_manifest(root)

    def test_manifest_rejects_paths_outside_the_evidence_directory(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("../outside.txt", "C:outside.txt", "/outside.txt"):
                with self.subTest(name=name):
                    (root / "SHA256SUMS").write_text("0" * 64 + "  " + name + "\n", encoding="utf-8")
                    with self.assertRaises(ValueError):
                        smoke.verify_manifest(root)

    def test_jni_log_transport_failure_retains_one_failure_image_and_health(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            args = SimpleNamespace(output=root / "probe", apk=root / "synthetic.apk", adb="must-not-execute",
                                   serial="emulator-5554")
            args.apk.write_bytes(b"synthetic unit-test input")
            jni = {"status": "unable", "reason": "Cannot capture runtime logcat.",
                   "environment": {"type": "emulator", "page_size": 16384},
                   "artifact": {"installed_sha256": smoke.APK_SHA256},
                   "scope": {"pid": "3001", "native_sha256": smoke.NATIVE_SHA256},
                   "commands": [{"name": "launch", "exit_code": 0, "timed_out": False,
                                 "stdout": "Status: ok\n", "stderr": ""}]}

            def transport(name, argv, timeout):
                if name.endswith("_pull"):
                    Path(argv[-1]).write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
                                               + struct.pack(">II", 1920, 1080))
                stdout = "3001\n" if name in ("failure_pid", "final_pid") else "synthetic diagnostic output\n"
                return {"name": name, "argv": argv, "exit_code": 0, "timed_out": False,
                        "stdout": stdout, "stderr": "", "started_at": "unit-test", "duration_seconds": 0}

            with patch.object(smoke.runtime, "collect", return_value=jni), \
                    patch.object(smoke.runtime, "verify_report", return_value={"status": "unable"}), \
                    patch.object(smoke.runtime, "run_command", side_effect=transport), \
                    patch.object(smoke.subprocess, "Popen", side_effect=AssertionError("No real transport in unit tests")):
                report = smoke.collect(args)
            self.assertEqual([shot["file"] for shot in report["snapshots"]], ["screenshots/failure.png"])
            self.assertTrue((args.output / "screenshots/failure.png").is_file())
            self.assertEqual(report["status"], "unable")
            self.assertEqual(report["jni_status"], "unable")
            self.assertFalse(report["boundaries"]["ui_smoke_passed"])
            names = {entry["name"] for entry in report["commands"]}
            self.assertTrue({"failure_state", "failure_adb_version", "failure_logd_state", "failure_adbd_state",
                             "failure_logd_pid", "failure_adbd_pid", "failure_logcat_pids", "failure_log_buffers",
                             "final_meminfo", "final_activities"}.issubset(names))

    def test_unverified_environment_never_triggers_failure_capture(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            args = SimpleNamespace(output=root / "probe", apk=root / "synthetic.apk", adb="must-not-execute",
                                   serial="emulator-5554")
            jni = {"status": "unable", "environment": {"type": "unverified"}, "artifact": {},
                   "scope": {}, "commands": []}
            with patch.object(smoke.runtime, "collect", return_value=jni), \
                    patch.object(smoke.runtime, "verify_report", return_value={"status": "unable"}), \
                    patch.object(smoke.runtime, "run_command", side_effect=AssertionError("No unverified device capture")):
                report = smoke.collect(args)
            self.assertEqual(report["snapshots"], [])
            self.assertEqual(report["commands"], [])
            self.assertEqual(report["status"], "unable")


if __name__ == "__main__":
    unittest.main()
