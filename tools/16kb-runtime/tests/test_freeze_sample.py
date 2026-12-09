"""Execute the workflow freeze step with synthetic artifacts; no Gradle/device proof."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import textwrap
import unittest
import zipfile

WORKFLOW = Path(__file__).resolve().parents[3] / ".github/workflows/ndk-16kb-runtime-proof.yml"


class FreezeSampleTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.directory = self.root / "arbitrary provider output" / "nested"
        self.directory.mkdir(parents=True)
        self.apk = self.directory / "selected.apk"
        with zipfile.ZipFile(self.apk, "w") as archive:
            archive.writestr("lib/x86_64/libhello-jnicallback.so", b"synthetic freeze unit test")
        self.metadata_path = self.directory / "output-metadata.json"
        self.metadata = {"artifactType": {"type": "APK"}, "applicationId": "com.example.hellojnicallback",
                         "variantName": "debug", "elements": [{"outputFile": "selected.apk"}]}
        self.write_metadata()
        (self.root / "build-sample.log").write_text(f"BUILD SUCCESSFUL\nAPK: {self.apk}\n", encoding="utf-8")
        step = WORKFLOW.read_text(encoding="utf-8").split(
            "      - name: Freeze the fresh build output and its identity\n", 1)[1]
        self.code = textwrap.dedent(step.split("          python - <<'PY'\n", 1)[1].split("          PY\n", 1)[0])

    def write_metadata(self):
        self.metadata_path.write_text(json.dumps(self.metadata), encoding="utf-8")

    def freeze(self):
        env = dict(os.environ, GITHUB_OUTPUT=str(self.root / "github-output.txt"))
        return subprocess.run([sys.executable, "-B", "-c", self.code], cwd=self.root, env=env,
                              capture_output=True, text=True, encoding="utf-8")

    def rejected(self, marker):
        result = self.freeze()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(marker, result.stdout + result.stderr)
        self.assertFalse((self.root / "candidate/app.apk").exists())

    def test_freeze_sample_accepts_actual_provider_path_and_binds_hash(self):
        result = self.freeze()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        candidate = self.root / "candidate"
        self.assertEqual((candidate / "app.apk").read_bytes(), self.apk.read_bytes())
        self.assertEqual((candidate / "agp-output-metadata.json").read_bytes(), self.metadata_path.read_bytes())
        source = json.loads((candidate / "build-source.json").read_text())
        digest = hashlib.sha256(self.apk.read_bytes()).hexdigest()
        self.assertEqual(source["apk_sha256"], digest)
        self.assertEqual(source["application_id"], self.metadata["applicationId"])
        self.assertEqual(source["metadata_sha256"], hashlib.sha256(self.metadata_path.read_bytes()).hexdigest())
        self.assertEqual((self.root / "github-output.txt").read_text(), f"sha256={digest}\n")

    def test_freeze_sample_ignores_stale_conventional_output(self):
        stale = self.root / "ndk-samples/hello-jniCallback/app/build/outputs/apk/debug"
        stale.mkdir(parents=True)
        with zipfile.ZipFile(stale / "stale.apk", "w") as archive:
            archive.writestr("lib/x86_64/libhello-jnicallback.so", b"stale synthetic APK")
        (stale / "output-metadata.json").write_text(json.dumps(dict(
            self.metadata, elements=[{"outputFile": "stale.apk"}])))
        result = self.freeze()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / "candidate/app.apk").read_bytes(), self.apk.read_bytes())

    def test_freeze_sample_requires_one_provider_apk_line(self):
        for log in ("BUILD SUCCESSFUL\n", f"APK: {self.apk}\nAPK: {self.apk}\n"):
            with self.subTest(log=log):
                (self.root / "build-sample.log").write_text(log, encoding="utf-8")
                self.rejected("Expected one provider-selected APK")

    def test_freeze_sample_rejects_wrong_application_id(self):
        self.metadata["applicationId"] = "org.example.other"
        self.write_metadata()
        self.rejected("applicationId")

    def test_freeze_sample_rejects_wrong_variant(self):
        self.metadata["variantName"] = "release"
        self.write_metadata()
        self.rejected("variantName")

    def test_freeze_sample_rejects_non_apk_metadata(self):
        self.metadata["artifactType"]["type"] = "MERGED_MANIFESTS"
        self.write_metadata()
        self.rejected("Expected APK metadata")

    def test_freeze_sample_requires_one_metadata_element(self):
        for elements in ([], [{"outputFile": "selected.apk"}, {"outputFile": "second.apk"}]):
            with self.subTest(elements=elements):
                self.metadata["elements"] = elements
                self.write_metadata()
                self.rejected("Expected one APK metadata element")

    def test_freeze_sample_rejects_mismatched_metadata_path(self):
        self.metadata["elements"][0]["outputFile"] = "other.apk"
        self.write_metadata()
        self.rejected("Metadata APK differs from provider-selected APK")

    def test_freeze_sample_rejects_missing_metadata(self):
        self.metadata_path.unlink()
        self.rejected("output-metadata.json")

    def test_freeze_sample_rejects_wrong_packaged_abi(self):
        with zipfile.ZipFile(self.apk, "w") as archive:
            archive.writestr("lib/arm64-v8a/libhello-jnicallback.so", b"synthetic wrong ABI")
        self.rejected("Expected only x86_64")


if __name__ == "__main__":
    unittest.main()
