"""Isolated deterministic bundle-builder tests; no downloads or real installed tools."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
import build_component_bundles as builder


def digest(value):
    return hashlib.sha256(value).hexdigest()


class BundleBuilderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        source = self.root / "paketleme" / "araclar"
        source.mkdir(parents=True)
        self.config = {"destination": "paketleme/araclar", "files": {}}
        for group in builder.GROUPS:
            folder = source / group
            folder.mkdir()
            for name in builder.REQUIRED[group]:
                payload = (group + "/" + name).encode("utf-8")
                (folder / name).write_bytes(payload)
                self.config["files"][group + "/" + name] = digest(payload)
        self.save()

    def save(self):
        (self.root / "build-dependency.json").write_text(json.dumps(self.config))

    def build(self):
        return builder.build_bundles(self.root, self.root / "out")

    def test_three_independent_verified_zips(self):
        result = self.build()
        self.assertEqual(set(result["components"]), set(builder.GROUPS))
        self.assertEqual(result["status"], "review_required")
        self.assertNotIn("url", json.dumps(result))
        for group, detail in result["components"].items():
            archive = self.root / "out" / detail["filename"]
            self.assertEqual(builder.sha256_file(archive), detail["sha256"])
            with zipfile.ZipFile(archive) as zipfile_handle:
                self.assertEqual(set(zipfile_handle.namelist()), builder.REQUIRED[group])
                for name, value in detail["files"].items():
                    self.assertEqual(digest(zipfile_handle.read(name)), value)

    def test_reproducible_bytes(self):
        first = self.build()
        before = {g: p["sha256"] for g, p in first["components"].items()}
        second = self.build()
        self.assertEqual(before, {g: p["sha256"] for g, p in second["components"].items()})

    def test_modified_binary_is_rejected(self):
        (self.root / "paketleme" / "araclar" / "ffmpeg" / "ffmpeg.exe").write_bytes(b"tampered")
        with self.assertRaisesRegex(builder.BundleError, "SHA-256"):
            self.build()

    def test_missing_binary_is_rejected(self):
        (self.root / "paketleme" / "araclar" / "7zip" / "7z.dll").unlink()
        with self.assertRaises(builder.BundleError):
            self.build()

    def test_extra_nested_member_is_rejected(self):
        self.config["files"]["ffmpeg/rogue/nested.exe"] = digest(b"rogue")
        self.save()
        with self.assertRaises(builder.BundleError):
            self.build()

    def test_mkv_license_folder_is_preserved_as_safe_flat_member(self):
        folder = self.root / "paketleme" / "araclar" / "mkvtoolnix" / "licenses"
        folder.mkdir()
        (folder / "Boost-1.0.txt").write_bytes(b"license text")
        self.config["files"]["mkvtoolnix/licenses/Boost-1.0.txt"] = digest(b"license text")
        self.save()
        self.build()
        with zipfile.ZipFile(self.root / "out" / "MediAsist-mkvtoolnix-reviewed.zip") as z:
            self.assertEqual(z.read("licenses--Boost-1.0.txt"), b"license text")

    def test_missing_license_is_rejected(self):
        self.config["files"].pop("7zip/License.txt")
        self.save()
        with self.assertRaises(builder.BundleError):
            self.build()

    def test_path_outside_tool_root_forbidden(self):
        with self.assertRaises(builder.BundleError):
            builder.build_bundles(self.root, self.root / "paketleme" / "araclar" / "out")

    def test_bundle_never_contains_user_files(self):
        private = self.root / "paketleme" / "araclar" / "ffmpeg" / "token.json"
        private.write_text("secret")
        self.build()
        with zipfile.ZipFile(self.root / "out" / "MediAsist-ffmpeg-reviewed.zip") as z:
            self.assertNotIn("token.json", z.namelist())

if __name__ == "__main__":
    unittest.main()
