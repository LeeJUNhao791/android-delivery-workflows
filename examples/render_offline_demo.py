#!/usr/bin/env python3
"""Run offline Python probes and render the 15-second demo GIF + transcript.

Scope (100% offline, no device, emulator, JDK, bundletool, or bash required):
  1. `tools/adb-upgrade/upgrade.py diagnose examples/android-app/upgrade-demo/downgrade.example.txt`
     against the bundled install-failure log fixture (real CLI, exit 0).
  2. `tools/aab-preflight/preflight.py <tmp>/absent.aab --expect <tmp>/invalid-release.json`
     showing contract validation rejects malformed input before opening the bundle (real CLI, exit 2).
  3. `tools/aab-preflight/check_splits.py` driven with a simulated `.apks` ZIP and stub checker
     (same mock pattern as `tools/aab-preflight/tests/test_check_splits.py`; no bundletool/ELF check).
  4. Real `python -B -m unittest` runs for the pure-Python offline test suites:
     - `tools/adb-upgrade/tests/test_upgrade.py`
     - `tools/aab-preflight/tests/test_check_splits.py`
     - `tools/16kb-runtime/tests/test_runtime.py`, `test_luanti_ui_smoke.py`, `test_freeze_sample.py`
     (`test_environment_metadata.py` needs bash; `test_preflight.py` needs a built AAB + JDK/bundletool.)

Pass `--write-assets` (requires Pillow locally) to regenerate
`docs/assets/delivery-demo.gif` and `docs/assets/delivery-demo-transcript.txt`.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from typing import Any
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
BASE_FORBIDDEN_PATTERNS = (
    re.compile(r"[A-Za-z]:\\"),
    re.compile(r"(?:/Users/|/home/)"),
    re.compile(r"(?:ghp_|github_pat_)[A-Za-z0-9_]+"),
)


def _forbidden_patterns() -> tuple[re.Pattern[str], ...]:
    patterns = list(BASE_FORBIDDEN_PATTERNS)
    seen: set[str] = set()
    for candidate in (os.environ.get("USERNAME"), os.environ.get("USER"), Path.home().name):
        if candidate and len(candidate) >= 3:
            key = candidate.lower()
            if key not in seen:
                seen.add(key)
                patterns.append(re.compile(re.escape(candidate), re.IGNORECASE))
    return tuple(patterns)


def _sanitize(text: str, replacements: list[tuple[str, str]]) -> str:
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    for raw, token in replacements:
        if not raw:
            continue
        cleaned = cleaned.replace(raw, token)
        cleaned = cleaned.replace(raw.replace("\\", "/"), token)
    return cleaned


def _assert_sanitized(text: str, label: str) -> None:
    for pattern in _forbidden_patterns():
        match = pattern.search(text)
        if match:
            raise RuntimeError(f"Unsanitized token found in {label}: {match.group(0)!r}")


def _run_upgrade_diagnose() -> dict[str, Any]:
    fixture = ROOT / "examples/android-app/upgrade-demo/downgrade.example.txt"
    cli = ROOT / "tools/adb-upgrade/upgrade.py"
    started = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-B", str(cli), "diagnose", str(fixture)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    if proc.returncode != 0:
        raise RuntimeError(f"upgrade.py diagnose failed: {proc.stdout}\n{proc.stderr}")
    payload = json.loads(proc.stdout)
    assert payload["code"] == "INSTALL_FAILED_VERSION_DOWNGRADE", payload
    return {
        "exit_code": proc.returncode,
        "elapsed_ms": elapsed_ms,
        "payload": payload,
    }


def _run_preflight_invalid_contract() -> dict[str, Any]:
    cli = ROOT / "tools/aab-preflight/preflight.py"
    with tempfile.TemporaryDirectory(prefix="adw_demo_preflight_") as tmp_name:
        tmp = Path(tmp_name)
        config = tmp / "release.json"
        config.write_text('{"application_id": true}', encoding="utf-8")
        absent = tmp / "absent.aab"
        report_dir = tmp / "report"
        started = time.perf_counter()
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                str(cli),
                str(absent),
                "--expect",
                str(config),
                "--report-dir",
                str(report_dir),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        assert proc.returncode == 2, (proc.returncode, proc.stdout, proc.stderr)
        assert not report_dir.exists(), "report directory must not be created on invalid contract"
        stderr = _sanitize(proc.stderr.strip(), [(str(tmp), "<tmp>")])
        stderr = stderr.replace("<tmp>/release.json", "release.json").replace(
            "<tmp>\\release.json", "release.json"
        )
    return {
        "exit_code": proc.returncode,
        "elapsed_ms": elapsed_ms,
        "stderr": stderr,
    }


def _run_split_gate_stub_case(
    name: str,
    checker_results: list[tuple[str, int, dict[str, Any]]],
    expected_exit: int,
) -> dict[str, Any]:
    cli = ROOT / "tools/aab-preflight/check_splits.py"
    spec = importlib.util.spec_from_file_location("check_splits_demo", cli)
    assert spec and spec.loader
    gate = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(cli.parent), *sys.path]):
        spec.loader.exec_module(gate)

    with tempfile.TemporaryDirectory(prefix="adw_demo_splits_") as tmp_name:
        root = Path(tmp_name)
        apk_set = root / "candidate.apks"
        with ZipFile(apk_set, "w") as archive:
            archive.writestr("toc.pb", b"synthetic")
            for apk, code, report in checker_results:
                archive.writestr(apk, json.dumps({"code": code, "report": report}))
        checker = root / "stub_checker.py"
        checker.write_text(
            "import json, pathlib, sys\n"
            "payload = json.loads(pathlib.Path(sys.argv[1]).read_bytes())\n"
            "print(json.dumps(payload['report']))\n"
            "sys.exit(payload['code'])\n",
            encoding="utf-8",
        )
        jar = root / "bundletool.jar"
        jar.touch()
        report_dir = root / "report"
        stdout_buf = io.StringIO()
        started = time.perf_counter()
        with (
            patch.object(gate, "build_apk_set", return_value=apk_set),
            patch(
                "sys.argv",
                [
                    str(cli),
                    "candidate.aab",
                    "--checker",
                    str(checker),
                    "--bundletool",
                    str(jar),
                    "--report-dir",
                    str(report_dir),
                ],
            ),
            contextlib.redirect_stdout(stdout_buf),
        ):
            code = gate.main()
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        assert code == expected_exit, (name, code, stdout_buf.getvalue())
        summary = json.loads((report_dir / "arm64-16kb/summary.json").read_text(encoding="utf-8"))
        lines = [
            _sanitize(line, [(str(root), "<tmp>"), (str(ROOT), "<repo>")])
            for line in stdout_buf.getvalue().splitlines()
            if line.strip()
        ]
    return {
        "case": name,
        "exit_code": code,
        "result": summary["result"],
        "elapsed_ms": elapsed_ms,
        "stdout_lines": lines,
        "split_count": len(summary["splits"]),
    }


def _run_unittest_suite(label: str, targets: list[str], cwd: Path) -> dict[str, Any]:
    started = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", *targets],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    if proc.returncode != 0:
        raise RuntimeError(f"unittest suite {label} failed:\n{combined}")
    match = re.search(r"Ran (\d+) tests? in ([0-9.]+)s", combined)
    if not match:
        raise RuntimeError(f"Could not parse unittest summary for {label}:\n{combined}")
    count = int(match.group(1))
    reported_s = float(match.group(2))
    return {
        "label": label,
        "count": count,
        "reported_s": reported_s,
        "elapsed_ms": elapsed_ms,
        "exit_code": proc.returncode,
        "summary_line": f"Ran {count} tests in {reported_s:.3f}s — OK",
    }


def _render_gif(
    gif_path: Path,
    diag: dict[str, Any],
    contract: dict[str, Any],
    split_pass: dict[str, Any],
    split_fail: dict[str, Any],
    suites: list[dict[str, Any]],
) -> None:
    from PIL import Image, ImageDraw, ImageFont

    width, height = 960, 440
    font_candidates = [
        "C:/Windows/Fonts/consola.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]
    bold_candidates = [
        "C:/Windows/Fonts/consolab.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]

    def load_font(paths: list[str], size: int) -> Any:
        for fp in paths:
            if Path(fp).exists():
                return ImageFont.truetype(fp, size)
        return ImageFont.load_default()

    font = load_font(font_candidates, 15)
    font_bold = load_font(bold_candidates, 15)
    font_title = load_font(bold_candidates, 14)
    font_small = load_font(font_candidates, 13)

    c_bg = "#0b1020"
    c_chrome = "#111933"
    c_border = "#253252"
    c_text = "#e2e8f0"
    c_muted = "#94a3b8"
    c_cyan = "#38bdf8"
    c_green = "#34d399"
    c_red = "#f87171"
    c_amber = "#fbbf24"

    diag_code = diag["payload"]["code"]
    diag_hint = diag["payload"]["next_step"]
    total_tests = sum(s["count"] for s in suites)
    total_s = sum(s["reported_s"] for s in suites)

    scene1_cmd: list[tuple[str, bool, str]] = [
        (c_cyan, True, "$ python tools/adb-upgrade/upgrade.py diagnose \\"),
        (c_cyan, True, "    examples/android-app/upgrade-demo/downgrade.example.txt"),
    ]
    scene1_body: list[tuple[str, bool, str]] = [
        (c_green, True, f"[exit {diag['exit_code']}] ({diag['elapsed_ms']:.0f} ms) Parsed bundled install-failure log:"),
        (c_amber, False, f'  "code": "{diag_code}"'),
        (c_text, False, f'  "next_step": "{diag_hint}"'),
        (c_muted, False, ""),
        (c_cyan, True, "$ python tools/aab-preflight/preflight.py absent.aab --expect release.json"),
        (c_red, True, f"[exit {contract['exit_code']}] ({contract['elapsed_ms']:.0f} ms) Contract rejected before opening AAB:"),
        (c_red, False, f"  {contract['stderr']}"),
        (c_muted, False, "  (report directory not created; zero JDK/bundletool needed)"),
    ]

    scene2: list[tuple[str, bool, str]] = [
        (c_cyan, True, "# Simulated APK-set + stub checker (no bundletool or real ELF bytes)"),
        (c_cyan, True, "$ check_splits.py candidate.aab  # Case A: aligned + master split"),
        (c_green, True, f"[exit {split_pass['exit_code']}] result={split_pass['result']} ({split_pass['elapsed_ms']:.0f} ms)"),
        *((c_text, False, line) for line in split_pass["stdout_lines"][:2]),
        (c_muted, False, ""),
        (c_cyan, True, "$ check_splits.py candidate.aab  # Case B: ZIP-unaligned split"),
        (c_red, True, f"[exit {split_fail['exit_code']}] result={split_fail['result']} ({split_fail['elapsed_ms']:.0f} ms)"),
        *((c_amber if "ELF pass" in line else c_text, False, line) for line in split_fail["stdout_lines"][:3]),
    ]

    scene3: list[tuple[str, bool, str]] = [
        (c_cyan, True, "$ python -B -m unittest  # Offline pure-Python protocol suites"),
        (c_green, False, f"  [OK] {suites[0]['label']:<33} {suites[0]['count']:>2} tests  ({suites[0]['reported_s']:.3f}s)"),
        (c_green, False, f"  [OK] {suites[1]['label']:<33} {suites[1]['count']:>2} tests  ({suites[1]['reported_s']:.3f}s)"),
        (c_green, False, f"  [OK] {suites[2]['label']:<33} {suites[2]['count']:>2} tests  ({suites[2]['reported_s']:.3f}s)"),
        (c_muted, False, ""),
        (c_green, True, f"[PASS] {total_tests} offline unit tests passed in {total_s:.3f}s (exit 0)"),
        (c_muted, False, ""),
        (c_amber, False, "Skipped in no-SDK/no-bash mode:"),
        (c_muted, False, "  - test_environment_metadata.py (3 bash script tests)"),
        (c_muted, False, "  - test_preflight.py (needs built AAB + JDK 17 + bundletool)"),
        (c_cyan, False, "No device, emulator, network, or real APK/AAB executed in this GIF."),
    ]

    # 12 frames totaling exactly 15,000 ms
    frame_specs: list[tuple[str, list[tuple[str, bool, str]], int, float]] = [
        ("1/3 Diagnose & Contract", scene1_cmd, 800, 0.08),
        ("1/3 Diagnose & Contract", scene1_cmd + scene1_body[:3], 1400, 0.22),
        ("1/3 Diagnose & Contract", scene1_cmd + scene1_body[:5], 1100, 0.34),
        ("1/3 Diagnose & Contract", scene1_cmd + scene1_body, 2700, 0.48),
        ("2/3 Split Gate (Stub)", scene2[:2], 800, 0.56),
        ("2/3 Split Gate (Stub)", scene2[:4], 1100, 0.65),
        ("2/3 Split Gate (Stub)", scene2[:7], 900, 0.72),
        ("2/3 Split Gate (Stub)", scene2, 1700, 0.78),
        ("3/3 Offline Test Suites", scene3[:2], 800, 0.84),
        ("3/3 Offline Test Suites", scene3[:4], 900, 0.90),
        ("3/3 Offline Test Suites", scene3[:6], 900, 0.95),
        ("3/3 Offline Test Suites", scene3, 1900, 1.00),
    ]
    assert sum(spec[2] for spec in frame_specs) == 15_000

    frames: list[Image.Image] = []
    durations: list[int] = []
    probe_img = Image.new("RGB", (width, height), c_bg)
    probe_draw = ImageDraw.Draw(probe_img)
    max_text_w = width - 56

    for stage_label, lines, duration_ms, progress in frame_specs:
        img = Image.new("RGB", (width, height), c_bg)
        draw = ImageDraw.Draw(img)

        draw.rounded_rectangle(
            [(8, 8), (width - 9, height - 9)], radius=14, fill=c_bg, outline=c_border, width=2
        )
        draw.rounded_rectangle([(10, 10), (width - 11, 48)], radius=12, fill=c_chrome)
        draw.rectangle([(10, 34), (width - 11, 48)], fill=c_chrome)
        draw.line([(10, 48), (width - 11, 48)], fill=c_border, width=1)

        draw.ellipse([(26, 23), (38, 35)], fill="#ef4444")
        draw.ellipse([(46, 23), (58, 35)], fill="#f59e0b")
        draw.ellipse([(66, 23), (78, 35)], fill="#10b981")

        draw.text(
            (96, 21),
            "android-delivery-workflows — Offline Python Probes",
            fill=c_text,
            font=font_title,
        )
        pill_w = 236
        draw.rounded_rectangle(
            [(width - pill_w - 22, 17), (width - 22, 41)],
            radius=10,
            fill="#1e293b",
            outline="#334155",
        )
        draw.text((width - pill_w - 10, 22), stage_label, fill=c_cyan, font=font_small)

        y = 66
        line_h = 30
        for color, is_bold, text in lines:
            _assert_sanitized(text, "GIF frame line")
            fnt = font_bold if is_bold else font
            if text and probe_draw.textlength(text, font=fnt) > max_text_w:
                raise RuntimeError(f"Line overflows GIF width ({max_text_w}px): {text!r}")
            draw.text((28, y), text, fill=color, font=fnt)
            y += line_h

        bar_y = height - 28
        draw.rounded_rectangle([(28, bar_y), (width - 28, bar_y + 8)], radius=4, fill="#1e293b")
        fill_w = max(12, int((width - 56) * progress))
        bar_color = c_green if progress >= 0.85 else (c_amber if progress >= 0.55 else c_red)
        draw.rounded_rectangle([(28, bar_y), (28 + fill_w, bar_y + 8)], radius=4, fill=bar_color)

        frames.append(img.convert("P", palette=Image.ADAPTIVE, colors=96))
        durations.append(duration_ms)

    gif_path.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        gif_path,
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    write_assets = "--write-assets" in args

    diag = _run_upgrade_diagnose()
    contract = _run_preflight_invalid_contract()
    split_pass = _run_split_gate_stub_case(
        "aligned-and-master",
        [
            (
                "splits/base-arm64_v8a.apk",
                0,
                {
                    "status": "pass",
                    "libraries": [
                        {
                            "entry": "lib/arm64-v8a/libpageprobe.so",
                            "elf": "pass",
                            "zip": "pass",
                            "zip_data_offset": 16384,
                        }
                    ],
                },
            ),
            ("splits/base-master.apk", 3, {"status": "not_applicable", "libraries": []}),
        ],
        0,
    )
    split_fail = _run_split_gate_stub_case(
        "zip-only-failure",
        [
            (
                "feature/base-arm64_v8a.apk",
                1,
                {
                    "status": "fail",
                    "libraries": [
                        {
                            "entry": "lib/arm64-v8a/libpageprobe.so",
                            "elf": "pass",
                            "zip": "fail",
                            "zip_data_offset": 4096,
                        }
                    ],
                },
            ),
            ("splits/base-master.apk", 3, {"status": "not_applicable", "libraries": []}),
        ],
        1,
    )
    suites = [
        _run_unittest_suite(
            "adb-upgrade/tests",
            ["discover", "-s", "tools/adb-upgrade/tests"],
            ROOT,
        ),
        _run_unittest_suite(
            "aab-preflight/test_check_splits",
            ["tools/aab-preflight/tests/test_check_splits.py"],
            ROOT,
        ),
        _run_unittest_suite(
            "16kb-runtime/tests (py-only)",
            [
                "tools/16kb-runtime/tests/test_runtime.py",
                "tools/16kb-runtime/tests/test_luanti_ui_smoke.py",
                "tools/16kb-runtime/tests/test_freeze_sample.py",
            ],
            ROOT,
        ),
    ]

    total_tests = sum(s["count"] for s in suites)
    total_s = sum(s["reported_s"] for s in suites)
    transcript_lines = [
        "=== android-delivery-workflows offline probe demo transcript ===",
        "Scope: local pure-Python CLI probes, stubbed split-gate check, and simulated unit tests.",
        "Excluded: device/emulator execution, JDK 17/bundletool AAB signing, and bash metadata tests.",
        "",
        "[1/4] python tools/adb-upgrade/upgrade.py diagnose examples/android-app/upgrade-demo/downgrade.example.txt",
        f"exit={diag['exit_code']} ({diag['elapsed_ms']:.1f} ms)",
        json.dumps(diag["payload"], indent=2),
        "",
        "[2/4] python tools/aab-preflight/preflight.py <tmp>/absent.aab --expect release.json --report-dir <tmp>/report",
        f"exit={contract['exit_code']} ({contract['elapsed_ms']:.1f} ms)",
        f"stderr: {contract['stderr']}",
        "report_dir_created: false",
        "",
        "[3/4] tools/aab-preflight/check_splits.py (simulated .apks ZIP + stub checker; no bundletool/ELF)",
        f"Case A (aligned + master): exit={split_pass['exit_code']} result={split_pass['result']} ({split_pass['elapsed_ms']:.1f} ms)",
        *split_pass["stdout_lines"],
        f"Case B (zip-only failure): exit={split_fail['exit_code']} result={split_fail['result']} ({split_fail['elapsed_ms']:.1f} ms)",
        *split_fail["stdout_lines"],
        "",
        "[4/4] python -B -m unittest (pure-Python offline suites)",
        *(f"  {s['label']}: {s['summary_line']}" for s in suites),
        f"Total: {total_tests} tests passed in {total_s:.3f}s (exit 0)",
        "Excluded from offline probe: test_environment_metadata.py (bash), test_preflight.py (built AAB + JDK/bundletool).",
        "",
    ]
    transcript = "\n".join(transcript_lines)
    _assert_sanitized(transcript, "transcript")
    print(transcript, end="")

    if write_assets:
        assets_dir = ROOT / "docs/assets"
        transcript_path = assets_dir / "delivery-demo-transcript.txt"
        gif_path = assets_dir / "delivery-demo.gif"
        transcript_path.write_text(transcript, encoding="utf-8", newline="\n")
        _render_gif(gif_path, diag, contract, split_pass, split_fail, suites)
        print(f"Wrote {transcript_path.relative_to(ROOT)} ({transcript_path.stat().st_size} bytes)")
        print(f"Wrote {gif_path.relative_to(ROOT)} ({gif_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
