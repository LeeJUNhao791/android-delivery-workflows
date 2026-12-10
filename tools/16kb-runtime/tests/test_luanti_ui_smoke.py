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

FULLSCREEN_XML = '''<hierarchy><node package="android" resource-id="android:id/immersive_cling_title"
text="Viewing full screen"/><node package="android" resource-id="android:id/ok" text="Got it"
class="android.widget.Button" enabled="true" clickable="true" bounds="[475,166][546,214]"/></hierarchy>'''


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
            ordered = [entry["name"] for entry in report["commands"]]
            self.assertLess(ordered.index("final_pid"), ordered.index("failure_screencap"))
            self.assertEqual(ordered.count("failure_screencap"), 1)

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

    def test_preparation_records_guest_boot_age_without_calling_it_stable(self):
        self.assertTrue(hasattr(smoke, "prepare"), "Recorded boot-age preparation does not exist yet")
        with TemporaryDirectory() as directory:
            elapsed = [0.0]
            args = SimpleNamespace(output=Path(directory) / "preparation", adb="must-not-execute", serial="emulator-5554")

            def execute(name, argv, timeout):
                stdout = {"prepare_state": "device\n", "prepare_qemu": "1\n", "prepare_page_size": "16384\n"}.get(name, "2026-12-10T00:00:00+0000\n")
                if name == "prepare_uptime":
                    stdout = f"{40 + elapsed[0]} 8.6\n"
                return {"name": name, "argv": argv, "exit_code": 0, "timed_out": False,
                        "stdout": stdout, "stderr": "", "started_at": "unit-test", "duration_seconds": 0}

            report = smoke.prepare(args, execute, lambda: elapsed[0], lambda seconds: elapsed.__setitem__(0, elapsed[0] + seconds))
            self.assertEqual(report["status"], "condition_met")
            self.assertEqual(report["guest_uptime_before_seconds"], 40)
            self.assertEqual(report["guest_uptime_after_seconds"], 120)
            self.assertEqual(report["elapsed_runner_seconds"], 80)
            self.assertEqual(report["minimum_guest_uptime_seconds"], 120)
            self.assertFalse(report["system_stability_verified"])
            self.assertTrue((args.output / "report.json").is_file())

    def test_preparation_deadline_does_not_extend_for_an_unmet_condition(self):
        self.assertTrue(hasattr(smoke, "prepare"), "Recorded boot-age preparation does not exist yet")
        with TemporaryDirectory() as directory:
            elapsed = [0.0]
            args = SimpleNamespace(output=Path(directory) / "preparation", adb="must-not-execute", serial="emulator-5554")

            def execute(name, argv, timeout):
                self.assertLessEqual(timeout, 180 - elapsed[0])
                stdout = {"prepare_state": "device\n", "prepare_qemu": "1\n", "prepare_page_size": "16384\n",
                          "prepare_uptime": "40 8.6\n"}.get(name, "synthetic UTC\n")
                return {"name": name, "argv": argv, "exit_code": 0, "timed_out": False,
                        "stdout": stdout, "stderr": "", "started_at": "unit-test", "duration_seconds": 0}

            report = smoke.prepare(args, execute, lambda: elapsed[0], lambda seconds: elapsed.__setitem__(0, elapsed[0] + seconds))
            self.assertEqual(report["status"], "unable")
            self.assertEqual(report["elapsed_runner_seconds"], 180)
            self.assertTrue(all(entry["name"].startswith("prepare_") for entry in report["commands"]))

    def test_preparation_refuses_a_non_emulator_before_uptime_polling(self):
        self.assertTrue(hasattr(smoke, "prepare"), "Recorded boot-age preparation does not exist yet")
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(output=Path(directory) / "preparation", adb="must-not-execute", serial="emulator-5554")

            def execute(name, argv, timeout):
                self.assertIn(name, ("prepare_state", "prepare_qemu"))
                return {"name": name, "argv": argv, "exit_code": 0, "timed_out": False,
                        "stdout": "device\n" if name == "prepare_state" else "0\n", "stderr": "",
                        "started_at": "unit-test", "duration_seconds": 0}

            report = smoke.prepare(args, execute)
            self.assertEqual(report["status"], "unable")
            self.assertIsNone(report["guest_uptime_after_seconds"])

    def test_preparation_does_not_accept_a_command_finishing_after_deadline(self):
        with TemporaryDirectory() as directory:
            elapsed = [0.0]
            args = SimpleNamespace(output=Path(directory) / "preparation", adb="must-not-execute", serial="emulator-5554")

            def execute(name, argv, timeout):
                stdout = {"prepare_state": "device\n", "prepare_qemu": "1\n", "prepare_page_size": "16384\n",
                          "prepare_uptime": "120 8.6\n"}.get(name, "synthetic UTC\n")
                if name == "prepare_device_utc_after":
                    elapsed[0] = 181
                return {"name": name, "argv": argv, "exit_code": 0, "timed_out": False,
                        "stdout": stdout, "stderr": "", "started_at": "unit-test", "duration_seconds": 0}

            report = smoke.prepare(args, execute, lambda: elapsed[0], lambda _: None)
            self.assertEqual(report["status"], "unable")
            self.assertEqual(report["elapsed_runner_seconds"], 181)

    def test_fullscreen_button_requires_fixed_android_identity(self):
        self.assertTrue(hasattr(smoke, "fullscreen_button"), "Fixed fullscreen tutorial detector does not exist yet")
        result = smoke.fullscreen_button(FULLSCREEN_XML, [640, 320])
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["center"], [510, 190])
        self.assertEqual(result["bounds"], [475, 166, 546, 214])
        for xml in (FULLSCREEN_XML.replace('package="android"', 'package="net.minetest.minetest"'),
                    FULLSCREEN_XML.replace('android:id/ok', 'android:id/other'),
                    FULLSCREEN_XML.replace('Viewing full screen', 'Other title'),
                    FULLSCREEN_XML.replace('enabled="true"', 'enabled="false"'),
                    FULLSCREEN_XML.replace('clickable="true"', 'clickable="false"')):
            with self.subTest(xml=xml):
                self.assertNotEqual(smoke.fullscreen_button(xml, [640, 320])["status"], "matched")

    def test_fullscreen_button_rejects_invalid_and_outside_bounds(self):
        self.assertTrue(hasattr(smoke, "fullscreen_button"), "Fixed fullscreen tutorial detector does not exist yet")
        for bounds in ("[-1,166][546,214]", "[475,214][546,166]", "[475,166][475,214]",
                       "[475,166][641,214]", "[475,166][546,321]", "not bounds"):
            with self.subTest(bounds=bounds):
                xml = FULLSCREEN_XML.replace("[475,166][546,214]", bounds)
                self.assertNotEqual(smoke.fullscreen_button(xml, [640, 320])["status"], "matched")

    def test_fullscreen_button_rejects_ambiguous_or_missing_nodes(self):
        self.assertTrue(hasattr(smoke, "fullscreen_button"), "Fixed fullscreen tutorial detector does not exist yet")
        for xml in ("<hierarchy/>", "malformed XML", FULLSCREEN_XML.replace('</hierarchy>',
                    '<node text="Got it" package="android"/></hierarchy>')):
            with self.subTest(xml=xml):
                self.assertNotEqual(smoke.fullscreen_button(xml, [640, 320])["status"], "matched")

    def fullscreen_transport(self, xml, pid):
        calls = []

        def step(name, *argv):
            calls.append((name, argv))
            if name == "fullscreen_pull":
                Path(argv[-1]).write_text(xml, encoding="utf-8")
            return {"name": name, "argv": list(argv), "exit_code": 0, "timed_out": False,
                    "stdout": pid + "\n" if name == "fullscreen_pid" else "", "stderr": ""}
        return calls, step

    def test_fullscreen_handler_does_not_tap_a_nonmatching_dialog(self):
        self.assertTrue(hasattr(smoke, "acknowledge_fullscreen"), "Fixed fullscreen tutorial handler does not exist yet")
        with TemporaryDirectory() as directory:
            calls, step = self.fullscreen_transport("<hierarchy/>", "7418")
            result = smoke.acknowledge_fullscreen(step, lambda *a: self.fail("No post-tap image without tap"),
                                                 Path(directory), [640, 320], "7418")
            self.assertFalse(result["input_sent"])
            self.assertEqual([name for name, _ in calls], ["fullscreen_dump", "fullscreen_pull"])

    def test_fullscreen_handler_blocks_a_changed_pid(self):
        self.assertTrue(hasattr(smoke, "acknowledge_fullscreen"), "Fixed fullscreen tutorial handler does not exist yet")
        with TemporaryDirectory() as directory:
            calls, step = self.fullscreen_transport(FULLSCREEN_XML, "9999")
            result = smoke.acknowledge_fullscreen(step, lambda *a: self.fail("No image without tap"),
                                                 Path(directory), [640, 320], "7418")
            self.assertFalse(result["input_sent"])
            self.assertEqual(result["observed_pid_sample"], "9999")
            self.assertNotIn("fullscreen_confirm_tap", [name for name, _ in calls])

    def test_fullscreen_handler_sends_one_fixed_confirmation_and_retains_after_image(self):
        self.assertTrue(hasattr(smoke, "acknowledge_fullscreen"), "Fixed fullscreen tutorial handler does not exist yet")
        with TemporaryDirectory() as directory:
            calls, step = self.fullscreen_transport(FULLSCREEN_XML, "7418")
            captures = []

            def capture(label, offset):
                captures.append((label, offset))
                return {"file": "screenshots/system-confirmation-after.png"}

            with patch.object(smoke.time, "sleep") as sleep:
                result = smoke.acknowledge_fullscreen(step, capture, Path(directory), [640, 320], "7418")
            self.assertTrue(result["input_sent"])
            self.assertEqual([argv for name, argv in calls if name == "fullscreen_confirm_tap"],
                             [("shell", "input", "tap", "510", "190")])
            self.assertEqual(captures, [("system-confirmation-after", 5)])
            self.assertEqual(result["after_screenshot"]["file"], "screenshots/system-confirmation-after.png")
            sleep.assert_called_once_with(1)

    def test_system_confirmation_keeps_the_three_original_probe_images(self):
        self.assertTrue(hasattr(smoke, "acknowledge_fullscreen"), "Fixed fullscreen tutorial handler does not exist yet")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            args = SimpleNamespace(output=root / "probe", apk=root / "synthetic.apk", adb="must-not-execute", serial="emulator-5554")
            args.apk.write_bytes(b"synthetic input")
            jni = {"status": "pass", "environment": {"type": "emulator", "page_size": 16384},
                   "artifact": {"installed_sha256": smoke.APK_SHA256}, "scope": {"pid": "7418", "native_sha256": smoke.NATIVE_SHA256},
                   "commands": []}

            def transport(name, argv, timeout):
                if name == "fullscreen_pull":
                    Path(argv[-1]).write_text(FULLSCREEN_XML, encoding="utf-8")
                elif name.endswith("_pull"):
                    Path(argv[-1]).write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 640, 320))
                return {"name": name, "argv": argv, "exit_code": 0, "timed_out": False,
                        "stdout": "7418\n" if name.endswith("_pid") else "", "stderr": ""}

            with patch.object(smoke.runtime, "collect", return_value=jni), \
                    patch.object(smoke.runtime, "verify_report", return_value={"status": "pass"}), \
                    patch.object(smoke.runtime, "run_command", side_effect=transport), patch.object(smoke.time, "sleep"):
                report = smoke.collect(args)
            self.assertEqual([shot["file"] for shot in report["snapshots"]],
                             ["screenshots/s05.png", "screenshots/s15.png", "screenshots/s30.png"])
            self.assertTrue(report["system_fullscreen_prompt"]["input_sent"])
            self.assertTrue((args.output / "screenshots/system-confirmation-after.png").is_file())
            self.assertNotIn("pid_samples", report["incomplete_commands"])
            self.assertFalse(report["boundaries"]["ui_smoke_passed"])

    def test_failed_or_timed_out_current_s05_capture_cannot_authorize_input(self):
        for failed_name, exit_code, timed_out in (("s05_screencap", 1, False), ("s05_screencap", 0, True),
                                                 ("s05_pull", 1, False), ("s05_pull", 0, True)):
            with self.subTest(command=failed_name, exit_code=exit_code, timed_out=timed_out), TemporaryDirectory() as directory:
                root = Path(directory)
                args = SimpleNamespace(output=root / "probe", apk=root / "synthetic.apk", adb="must-not-execute", serial="emulator-5554")
                args.apk.write_bytes(b"synthetic input")
                jni = {"status": "pass", "environment": {"type": "emulator", "page_size": 16384},
                       "artifact": {"installed_sha256": smoke.APK_SHA256},
                       "scope": {"pid": "7418", "native_sha256": smoke.NATIVE_SHA256}, "commands": []}

                def transport(name, argv, timeout):
                    if name == "fullscreen_pull":
                        Path(argv[-1]).write_text(FULLSCREEN_XML, encoding="utf-8")
                    elif name.endswith("_pull"):
                        # A stale or partial pull can still leave a parseable PNG header.
                        Path(argv[-1]).write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 640, 320))
                    return {"name": name, "argv": argv, "exit_code": exit_code if name == failed_name else 0,
                            "timed_out": timed_out if name == failed_name else False,
                            "stdout": "7418\n" if name.endswith("_pid") else "", "stderr": ""}

                with patch.object(smoke.runtime, "collect", return_value=jni), \
                        patch.object(smoke.runtime, "verify_report", return_value={"status": "pass"}), \
                        patch.object(smoke.runtime, "run_command", side_effect=transport), patch.object(smoke.time, "sleep"):
                    report = smoke.collect(args)
                self.assertEqual(report["snapshots"][0]["size"], [640, 320])
                self.assertFalse(report["snapshots"][0]["capture_commands_succeeded"])
                self.assertFalse(report["system_fullscreen_prompt"]["input_sent"])
                self.assertNotIn("fullscreen_confirm_tap", [entry["name"] for entry in report["commands"]])

    def segmented_fixture(self, root, status="pass", early_death=False, startup=True, settings_pid=None):
        events = []
        clock = [100.0]
        state = {"core_done": False, "verified": False, "running": False}
        prefix = "12-10 10:00:00.001   500   501 I ActivityManager: "
        core_log = prefix + "Start proc 7418:net.minetest.minetest/u0a207 for next-top-activity\n" if startup else ""
        if early_death:
            core_log += "12-10 10:00:00.002   147   147 I lowmemorykiller: Kill 'net.minetest.minetest' (7000), uid 10207\n"
        stream_log = "12-10 10:00:01.001  7418  7419 I fixture: post-JNI stream\n"
        final_log = "12-10 10:00:31.001  7418  7419 I fixture: final snapshot\n"
        args = SimpleNamespace(output=root / "probe", apk=root / "synthetic.apk", adb="must-not-execute", serial="emulator-5554")
        args.apk.write_bytes(b"synthetic input")

        def transport(name, argv, timeout):
            events.append((name, state["running"]))
            if name == "fullscreen_pull":
                Path(argv[-1]).write_text("<hierarchy/>", encoding="utf-8")
            elif name.endswith("_pull"):
                Path(argv[-1]).write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 640, 320))
            stdout = core_log if name == "logcat" else final_log if name == "final_logcat" else "7418\n" if name.endswith("_pid") else ""
            if name == "settings_pid" and settings_pid is not None:
                stdout = settings_pid + "\n"
            return {"name": name, "argv": list(argv), "exit_code": 0, "timed_out": False,
                    "stdout": stdout, "stderr": "", "started_at": "synthetic-test", "duration_seconds": 0}

        def core(core_args, execute):
            launch = execute("launch", [args.adb, "-s", args.serial, "shell", "am", "start"], 1)
            logs = execute("logcat", [args.adb, "-s", args.serial, "logcat", "-d", "-b", "all"], 1)
            state["core_done"] = True
            events.append(("core_done", state["running"]))
            return {"status": status, "environment": {"type": "emulator", "page_size": 16384},
                    "artifact": {"installed_sha256": smoke.APK_SHA256},
                    "scope": {"pid": "7418" if status == "pass" else None, "native_sha256": smoke.NATIVE_SHA256},
                    "commands": [launch, logs]}

        def verify(*args):
            state["verified"] = True
            events.append(("verified", state["running"]))
            return {"status": status}

        class Process:
            returncode = None

            def poll(self):
                return self.returncode

            def terminate(self):
                events.append(("stream_stop", state["running"]))
                self.returncode = -15
                state["running"] = False

            def wait(self, timeout):
                events.append(("stream_wait", state["running"]))
                return self.returncode

        def start(argv, stdout, stderr):
            events.append(("stream_start", state["core_done"], state["verified"]))
            state["running"] = True
            stdout.write(stream_log.encode())
            stdout.flush()
            return Process()

        with patch.object(smoke.runtime, "collect", side_effect=core), \
                patch.object(smoke.runtime, "verify_report", side_effect=verify), \
                patch.object(smoke.runtime, "run_command", side_effect=transport), \
                patch.object(smoke.subprocess, "Popen", side_effect=start), \
                patch.object(smoke.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(smoke.time, "sleep", side_effect=lambda seconds: clock.__setitem__(0, clock[0] + seconds)):
            report = smoke.collect(args)
        return report, events

    def test_post_jni_stream_starts_after_core_and_verify_then_stops_before_final_dump(self):
        with TemporaryDirectory() as directory:
            report, events = self.segmented_fixture(Path(directory))
        self.assertEqual([event for event in events if event[0] == "stream_start"], [("stream_start", True, True)])
        self.assertEqual([event[1] for event in events if event[0] == "logcat"], [False])
        names = [event[0] for event in events]
        self.assertIn("final_logcat", names)
        self.assertLess(names.index("stream_wait"), names.index("final_logcat"))
        self.assertEqual([event[1] for event in events if event[0] == "final_logcat"], [False])
        self.assertEqual(report["status"], "pending_visual")

    def test_core_nonpass_never_starts_the_post_jni_stream_or_upgrades_result(self):
        for status in ("unable", "fail"):
            with self.subTest(status=status), TemporaryDirectory() as directory:
                report, events = self.segmented_fixture(Path(directory), status=status)
                self.assertNotIn("stream_start", [event[0] for event in events])
                self.assertEqual(report["jni_status"], status)
                self.assertEqual(report["status"], status)

    def test_segmented_history_preserves_early_app_death_and_references_raw_commands(self):
        with TemporaryDirectory() as directory:
            report, _ = self.segmented_fixture(Path(directory), early_death=True)
            root = Path(directory) / "probe"
            coverage = report.get("log_coverage", {})
            self.assertIn("segments", coverage)
            for segment in coverage["segments"]:
                saved = __import__("json").loads((root / segment["report_file"]).read_text(encoding="utf-8"))
                for index in segment["command_indices"]:
                    entry = saved["commands"][index]
                    self.assertEqual(smoke.runtime.sha256(root / Path(segment["report_file"]).parent / entry["stdout_file"]), entry["stdout_sha256"])
        self.assertEqual(report["status"], "fail")
        self.assertTrue(report["process_history"]["termination_observed"])
        self.assertFalse(coverage["gapless_launch_coverage_claimed"])

    def test_missing_observed_start_event_keeps_segmented_probe_unable(self):
        with TemporaryDirectory() as directory:
            report, _ = self.segmented_fixture(Path(directory), startup=False)
        self.assertEqual(report["status"], "unable")
        self.assertIn("selected_pid_start_event", report["incomplete_commands"])

    def settings_fixture(self, bad_capture=None, changed_pid=None, failed_input=None):
        self.assertTrue(hasattr(smoke, "settings_back_scenario"), "Fixed Settings/Back scenario does not exist yet")
        events = []
        clock = [100.0]

        def step(name, *argv):
            events.append((name, argv))
            return {"name": name, "argv": list(argv), "exit_code": 1 if failed_input == (name, "exit") else 0,
                    "timed_out": failed_input == (name, "timeout"), "stderr": "",
                    "stdout": ("9999" if changed_pid == name else "7418") if name.endswith("_pid") else ""}

        def capture(label, offset):
            events.append(("capture", label))
            clock[0] += 0.25
            shot = {"file": f"screenshots/{label}.png", "capture_commands_succeeded": True, "size": [640, 320]}
            if bad_capture and bad_capture[0] == label:
                if bad_capture[1] == "size":
                    shot["size"] = [320, 640]
                elif bad_capture[1] == "error":
                    shot["error"] = "Synthetic PNG unavailable"
                else:
                    shot["capture_commands_succeeded"] = False
            return shot

        def sleep(seconds):
            events.append(("sleep", seconds))
            clock[0] += seconds

        with patch.object(smoke.time, "monotonic", side_effect=lambda: clock[0]), patch.object(smoke.time, "sleep", side_effect=sleep):
            result = smoke.settings_back_scenario(step, capture, "7418")
        return result, events

    def test_fixed_settings_back_retains_images_inputs_and_back_completion_clock(self):
        result, events = self.settings_fixture()
        self.assertEqual(result["status"], "pending_visual")
        self.assertEqual(result["visual_status"], "pending")
        self.assertEqual([value for name, value in events if name == "capture"],
                         ["menu-before-settings", "settings", "returned-menu", "returned-menu-30s"])
        self.assertEqual([value for name, value in events if name == "settings_open_tap"], [("shell", "input", "tap", "541", "41")])
        self.assertEqual([value for name, value in events if name == "settings_back_key"], [("shell", "input", "keyevent", "4")])
        self.assertEqual([value for name, value in events if name == "sleep"], [1, 1, 30])
        self.assertEqual(result["post_back_observation_elapsed_seconds"], 31.5)
        self.assertEqual(result["post_return_capture_observation_elapsed_seconds"], 30.25)
        self.assertEqual(result["observed_pid_samples"], ["7418"] * 4)

    def test_settings_inputs_require_current_successful_640x320_capture(self):
        for label in ("menu-before-settings", "settings"):
            for issue in ("commands", "size", "error"):
                with self.subTest(label=label, issue=issue):
                    result, events = self.settings_fixture(bad_capture=(label, issue))
                    self.assertEqual(result["status"], "unable")
                    names = [name for name, _ in events]
                    self.assertNotIn("settings_open_tap" if label == "menu-before-settings" else "settings_back_key", names)

    def test_settings_pid_change_blocks_next_input_and_retains_sample(self):
        for pid_name, blocked in (("menu-before-settings_pid", "settings_open_tap"), ("settings_pid", "settings_back_key")):
            with self.subTest(pid=pid_name):
                result, events = self.settings_fixture(changed_pid=pid_name)
                self.assertEqual(result["status"], "unable")
                self.assertIn("9999", result["observed_pid_samples"])
                self.assertNotIn(blocked, [name for name, _ in events])

    def test_failed_settings_input_retains_diagnostic_image_without_next_input(self):
        for issue in ("exit", "timeout"):
            with self.subTest(issue=issue):
                result, events = self.settings_fixture(failed_input=("settings_open_tap", issue))
                self.assertEqual(result["status"], "unable")
                self.assertIn(("capture", "settings"), events)
                self.assertNotIn("settings_back_key", [name for name, _ in events])

    def test_incomplete_post_back_evidence_cannot_be_pending_visual(self):
        for label in ("returned-menu", "returned-menu-30s"):
            with self.subTest(label=label):
                result, _ = self.settings_fixture(bad_capture=(label, "commands"))
                self.assertEqual(result["status"], "unable")

    def test_settings_scenario_runs_before_stream_stop_and_pid_replacement_still_fails(self):
        with TemporaryDirectory() as directory:
            report, events = self.segmented_fixture(Path(directory), settings_pid="9999")
        self.assertIn("settings_back", report)
        self.assertEqual(report["status"], "fail")
        self.assertTrue(report["process_history"]["selected_pid_changed"])
        names = [event[0] for event in events]
        self.assertLess(names.index("settings_open_tap"), names.index("stream_stop"))
        self.assertNotIn("settings_back_key", names)


if __name__ == "__main__":
    unittest.main()
