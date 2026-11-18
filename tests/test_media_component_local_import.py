"""Offline reviewed component import: no network, no installed-app mutations."""
import hashlib
import io
import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uygulama"))
import MedyaBilesenKurulumu as installation
import MedyaBilesenPinleri as pins


def sha(value):
    return hashlib.sha256(value).hexdigest()


class LocalComponentImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "reviewed.zip"
        self.target = self.root / "components"
        self.files = {"ffmpeg.exe": b"verified-a", "ffprobe.exe": b"verified-b",
                      "LICENSE": b"license", "README.txt": b"readme"}
        self.patcher = patch.dict(pins.PINNED_FILES, {
            "ffmpeg": {name: sha(data) for name, data in self.files.items()}
        })
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.make_archive()

    def make_archive(self, extra=None):
        with zipfile.ZipFile(self.source, "w") as bundle:
            for name, data in self.files.items():
                bundle.writestr(name, data)
            for name, data in (extra or []):
                bundle.writestr(name, data)

    def installed(self, **kwargs):
        with patch.object(installation, "_open",
                          side_effect=AssertionError("Network access forbidden")):
            return installation.install_local_reviewed(
                "ffmpeg", self.source, approved=True, root=self.target,
                validator=lambda *args, **extras: {
                    "status": "compatible", "version": "9.0.2"
                }, **kwargs
            )

    def test_known_good_offline_zip_installs_to_private_component_dir(self):
        value = self.installed()
        self.assertEqual(value["status"], "installed")
        folder = self.target / "ffmpeg"
        self.assertEqual((folder / "ffprobe.exe").read_bytes(), self.files["ffprobe.exe"])
        self.assertEqual(json.loads((folder / ".mediasist-managed.json").read_text())["component"], "ffmpeg")

    def test_selected_user_zip_is_preserved_but_stage_copy_is_deleted(self):
        original = self.source.read_bytes()
        self.installed()
        self.assertEqual(self.source.read_bytes(), original,
                         "User-selected ZIP must never be deleted")
        self.assertTrue((self.target / "ffmpeg" / "ffmpeg.exe").is_file())
        self.assertEqual({entry.name for entry in self.target.iterdir()}, {"ffmpeg"})
        self.assertFalse(any(self.target.rglob("download.zip")),
                         "Only installer-owned temporary ZIP copies are cleaned")

    def test_confirmation_required_even_for_local_file(self):
        with patch.object(installation, "_open",
                          side_effect=AssertionError("Network access forbidden")):
            with self.assertRaises(PermissionError):
                installation.install_local_reviewed("ffmpeg", self.source,
                                                      approved=False, root=self.target)
        self.assertFalse(self.target.exists())

    def test_mismatched_member_refused_with_no_install(self):
        self.files["ffmpeg.exe"] = b"modified"
        self.make_archive()
        with self.assertRaisesRegex(installation.ComponentInstallError, "SHA-256"):
            self.installed()
        self.assertFalse((self.target / "ffmpeg").exists())

    def test_extra_zip_member_refused(self):
        self.make_archive([("unknown.exe", b"rogue")])
        with self.assertRaises(installation.ComponentInstallError):
            self.installed()
        self.assertFalse((self.target / "ffmpeg").exists())

    def test_reparse_symlink_entry_refused(self):
        with zipfile.ZipFile(self.source, "w") as z:
            for name, data in self.files.items():
                entry = zipfile.ZipInfo(name)
                if name == "ffmpeg.exe":
                    entry.create_system = 3
                    entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(entry, data)
        with self.assertRaises(installation.ComponentInstallError):
            self.installed()

    def test_user_added_file_prevents_replacement(self):
        self.installed()
        folder = self.target / "ffmpeg"
        (folder / "personal-file.txt").write_text("preserve")
        with self.assertRaises(installation.ComponentInstallError):
            self.installed()
        self.assertEqual((folder / "personal-file.txt").read_text(), "preserve")

    def test_modified_previous_install_is_not_overwritten(self):
        self.installed()
        folder = self.target / "ffmpeg"
        (folder / "ffmpeg.exe").write_bytes(b"user-changed")
        with self.assertRaises(installation.ComponentInstallError):
            self.installed()
        self.assertEqual((folder / "ffmpeg.exe").read_bytes(), b"user-changed")

    def test_invalid_zip_never_replaces_verified_install(self):
        self.installed()
        original = (self.target / "ffmpeg" / "ffprobe.exe").read_bytes()
        self.source.write_bytes(b"not a zip archive")
        with self.assertRaises((zipfile.BadZipFile, installation.ComponentInstallError)):
            self.installed()
        self.assertEqual((self.target / "ffmpeg" / "ffprobe.exe").read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
