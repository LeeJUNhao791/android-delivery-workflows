"""Run metadata-copy commands against a synthetic SDK; no emulator/device proof."""

import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import textwrap
import unittest

WORKFLOW = Path(__file__).resolve().parents[3] / ".github/workflows/android-16kb-runtime.yml"


class EnvironmentMetadataTests(unittest.TestCase):
    def setUp(self):
        self.shell = shutil.which("sh")
        if not self.shell and (git := shutil.which("git")):
            candidate = Path(git).resolve().parents[1] / "bin/sh.exe"
            if candidate.is_file():
                self.shell = str(candidate)
        if not self.shell:
            self.skipTest("A POSIX shell is required to execute the workflow copy commands")
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.sdk = self.root / "synthetic sdk"
        self.records = {}
        for package in ("system-images/android-35/google_apis_ps16k/x86_64", "emulator"):
            for filename in ("source.properties", "package.xml"):
                source = self.sdk / package / filename
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes(f"synthetic {package}/{filename}\n".encode())
                destination = ("emulator-" if package == "emulator" else "") + filename
                self.records[destination] = source
        block = WORKFLOW.read_text(encoding="utf-8").split("          pre-emulator-launch-script: |\n", 1)[1]
        self.script = textwrap.dedent(block.split("          script: |\n", 1)[0])

    def capture(self):
        env = dict(os.environ, ANDROID_HOME=self.sdk.as_posix())
        for command in self.script.splitlines():
            result = subprocess.run([self.shell, "-c", command], cwd=self.root, env=env,
                                    capture_output=True, text=True, encoding="utf-8")
            if result.returncode:
                return result
        return result

    def test_installed_sdk_metadata_is_copied_without_executing_emulator(self):
        result = self.capture()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        output = self.root / "build/runtime-environment"
        self.assertEqual({path.name for path in output.iterdir()}, set(self.records))
        for name, source in self.records.items():
            self.assertEqual((output / name).read_bytes(), source.read_bytes())

    def test_missing_emulator_metadata_is_a_setup_failure(self):
        for name in ("emulator-source.properties", "emulator-package.xml"):
            with self.subTest(name=name):
                source = self.records[name]
                content = source.read_bytes()
                source.unlink()
                result = self.capture()
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(source.name, result.stderr)
                source.write_bytes(content)


if __name__ == "__main__":
    unittest.main()
