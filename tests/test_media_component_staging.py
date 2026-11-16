"""Offline, fake-ZIP tests for pinning, consent, safe extraction and rollback."""
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock
import zipfile
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uygulama"))
import MedyaBilesenKurulumu as installer

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def fixture(names, *, group="ffmpeg", url="https://www.gyan.dev/ffmpeg/builds/test.zip"):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, value in names:
            z.writestr(name, value)
    payload = stream.getvalue()
    plan = {
        "url": url, "sha256": sha(payload),
        "minimum_version": "9.0",
        "files": {name: sha(value) for name, value in names},
    }
    return payload, {group: plan}

class VerifiedStagingTests(unittest.TestCase):
    def fake_validator(self, group, folder, **kwargs):
        return {"status": "compatible", "version": "9.0.2"}

    def valid(self):
        return fixture([("ffmpeg.exe", b"fake-ffmpeg"),
                        ("ffprobe.exe", b"fake-ffprobe")])

    def install(self, root, payload, catalog, **kwargs):
        return installer.install_component(
            "ffmpeg", approved=True, root=root, catalog=catalog,
            opener=lambda url: io.BytesIO(payload),
            validator=self.fake_validator, **kwargs)

    def test_requires_explicit_approval_before_download(self):
        payload, catalog = self.valid()
        opener = Mock(side_effect=AssertionError("network used"))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PermissionError):
                installer.install_component("ffmpeg", approved=False, root=tmp,
                                            catalog=catalog, opener=opener)
        opener.assert_not_called()

    def test_cannot_install_without_reviewed_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(installer.ComponentInstallError):
                installer.install_component("ffmpeg", approved=True, root=tmp,
                                            opener=Mock())

    def test_good_pinned_zip_installs_to_owned_directory(self):
        payload, catalog = self.valid()
        with tempfile.TemporaryDirectory() as tmp:
            result = self.install(tmp, payload, catalog)
            self.assertEqual(result["status"], "installed")
            root = Path(tmp) / "ffmpeg"
            self.assertEqual((root / "ffprobe.exe").read_bytes(), b"fake-ffprobe")
            self.assertEqual(json.loads((root / ".mediasist-managed.json").read_text())["managed_by"], "MediAsist")
            self.assertEqual(set(Path(tmp).iterdir()), {root})

    def test_success_removes_only_download_and_staging_files(self):
        payload, catalog = self.valid()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "MediAsist" / "components"
            base.mkdir(parents=True)
            personal = base / "user-settings.txt"
            personal.write_text("do not delete", encoding="utf-8")
            result = self.install(base, payload, catalog)
            self.assertEqual(result["status"], "installed")
            self.assertEqual(personal.read_text(encoding="utf-8"), "do not delete")
            self.assertEqual(
                {entry.name for entry in base.iterdir()},
                {"ffmpeg", "user-settings.txt"},
            )
            self.assertTrue((base / "ffmpeg" / "ffmpeg.exe").is_file())
            self.assertTrue((base / "ffmpeg" / "ffprobe.exe").is_file())
            self.assertFalse(any(base.rglob("download.zip")))

    def test_failed_download_cleans_staging_preserves_existing_tools(self):
        payload, catalog = self.valid()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.install(base, payload, catalog)
            before = (base / "ffmpeg" / "ffmpeg.exe").read_bytes()
            with self.assertRaises(installer.ComponentInstallError):
                self.install(base, payload + b"tampered", catalog)
            self.assertEqual((base / "ffmpeg" / "ffmpeg.exe").read_bytes(), before)
            self.assertEqual({entry.name for entry in base.iterdir()}, {"ffmpeg"})
            self.assertFalse(any(base.rglob("download.zip")))

    def test_reinstall_cleans_old_backup_and_keeps_verified_tools(self):
        payload, catalog = self.valid()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.install(base, payload, catalog)
            self.install(base, payload, catalog)
            self.assertEqual({entry.name for entry in base.iterdir()}, {"ffmpeg"})
            self.assertTrue((base / "ffmpeg" / ".mediasist-managed.json").is_file())
            self.assertFalse(any(base.rglob("previous")))
            self.assertFalse(any(base.rglob("download.zip")))

    def test_wrong_archive_hash_keeps_old(self):
        payload, catalog = self.valid()
        with tempfile.TemporaryDirectory() as tmp:
            self.install(tmp, payload, catalog)
            prior = (Path(tmp) / "ffmpeg" / "ffmpeg.exe").read_bytes()
            with self.assertRaises(installer.ComponentInstallError):
                self.install(tmp, payload + b"tampered", catalog)
            self.assertEqual((Path(tmp) / "ffmpeg" / "ffmpeg.exe").read_bytes(), prior)

    def test_wrong_member_hash_keeps_old(self):
        payload, catalog = self.valid()
        catalog["ffmpeg"]["files"]["ffmpeg.exe"] = sha(b"wrong")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(installer.ComponentInstallError):
                self.install(tmp, payload, catalog)
            self.assertFalse((Path(tmp) / "ffmpeg").exists())

    def test_path_traversal_rejected(self):
        payload, catalog = fixture([("../escape.exe", b"bad"),
                                    ("ffmpeg.exe", b"a"),
                                    ("ffprobe.exe", b"b")])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(installer.ComponentInstallError):
                self.install(tmp, payload, catalog)
            self.assertFalse((Path(tmp).parent / "escape.exe").exists())

    def test_unexpected_archive_entry_rejected(self):
        payload, catalog = self.valid()
        rogue = io.BytesIO()
        with zipfile.ZipFile(rogue, "w") as z:
            z.writestr("ffmpeg.exe", b"fake-ffmpeg")
            z.writestr("ffprobe.exe", b"fake-ffprobe")
            z.writestr("rogue.exe", b"danger")
        catalog["ffmpeg"]["sha256"] = sha(rogue.getvalue())
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(installer.ComponentInstallError):
                self.install(tmp, rogue.getvalue(), catalog)

    def test_unreviewed_system_directory_not_overwritten(self):
        payload, catalog = self.valid()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "ffmpeg"
            target.mkdir()
            (target / "user-file.txt").write_text("keep")
            with self.assertRaises(installer.ComponentInstallError):
                self.install(tmp, payload, catalog)
            self.assertEqual((target / "user-file.txt").read_text(), "keep")

    def test_bad_version_preserves_previous(self):
        payload, catalog = self.valid()
        with tempfile.TemporaryDirectory() as tmp:
            self.install(tmp, payload, catalog)
            with self.assertRaises(installer.ComponentInstallError):
                installer.install_component(
                    "ffmpeg", approved=True, root=tmp, catalog=catalog,
                    opener=lambda url: io.BytesIO(payload),
                    validator=lambda *a, **kw: {"status": "version_mismatch"},
                )
            self.assertTrue((Path(tmp) / "ffmpeg" / "ffprobe.exe").is_file())

    def test_unapproved_host_rejected(self):
        payload, catalog = self.valid()
        catalog["ffmpeg"]["url"] = "https://malware.invalid/tool.zip"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(installer.ComponentInstallError):
                self.install(tmp, payload, catalog)

    def test_invalid_member_case_duplicate_rejected(self):
        payload, catalog = fixture([("ffmpeg.exe", b"a"), ("FFMPEG.EXE", b"b"),
                                    ("ffprobe.exe", b"c")])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(installer.ComponentInstallError):
                self.install(tmp, payload, catalog)

    def test_symlink_component_root_rejected(self):
        payload, catalog = self.valid()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "folder"
            folder.mkdir()
            link = Path(tmp) / "link"
            try:
                link.symlink_to(folder, target_is_directory=True)
            except OSError:
                self.skipTest("Symlink privileges unavailable")
            with self.assertRaises(installer.ComponentInstallError):
                self.install(link, payload, catalog)

if __name__ == "__main__":
    unittest.main()
