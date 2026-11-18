"""Test approved direct official downloads after normal app installation.

Offline fixtures model vendor archives; no Windows installer, network or
user files are touched. Hash mismatch, consent and cleanup remain enforced.
"""
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uygulama"))
import MedyaBilesenResmi as official
import MedyaBilesenPinleri as pins


def sha(b):
    return hashlib.sha256(b).hexdigest()


class OfficialComponentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "components"
        self.files = {"ffmpeg.exe": b"ffmpeg", "ffprobe.exe": b"ffprobe"}
        self.pins = patch.dict(pins.PINNED_FILES, {
            "ffmpeg": {name: sha(value) for name, value in self.files.items()}
        })
        self.pins.start()
        self.addCleanup(self.pins.stop)
        self.archive = b"synthetic official archive"
        plan = dict(official.OFFICIAL["ffmpeg"])
        plan["sha256"] = sha(self.archive)
        self.plan = patch.dict(official.OFFICIAL, {"ffmpeg": plan})
        self.plan.start()
        self.addCleanup(self.plan.stop)
        self.calls = []

    def opener(self, request, timeout):
        self.calls.append(request.full_url)
        return io.BytesIO(self.archive)

    def unpacker(self, archive, target, group):
        self.assertEqual(group, "ffmpeg")
        target.mkdir()
        result = {}
        for name, value in self.files.items():
            file = target / name
            file.write_bytes(value)
            result[name] = file
        return result

    def install(self):
        return official.install_official(
            "ffmpeg", approved=True, root=self.root,
            opener=self.opener, unpacker=self.unpacker,
            validator=lambda *args, **kwargs: {
                "status": "compatible", "version": "9.0.2"
            })

    def test_can_install_after_app_is_already_running(self):
        result = self.install()
        self.assertEqual(result["status"], "installed")
        self.assertEqual(self.calls, [official.OFFICIAL["ffmpeg"]["url"]])
        self.assertTrue((self.root / "ffmpeg" / "ffmpeg.exe").is_file())
        self.assertTrue((self.root / "ffmpeg" / "ffprobe.exe").is_file())
        self.assertEqual({p.name for p in self.root.iterdir()}, {"ffmpeg"})
        self.assertFalse(any(self.root.rglob("official.7z")))
        self.assertFalse(any(self.root.rglob("reviewed.zip")))

    def test_reinstall_keeps_only_verified_component_files(self):
        self.install()
        self.install()
        self.assertEqual({p.name for p in self.root.iterdir()}, {"ffmpeg"})
        self.assertTrue((self.root / "ffmpeg" / ".mediasist-managed.json").is_file())

    def test_consent_is_required_before_download_or_folder_creation(self):
        with self.assertRaises(PermissionError):
            official.install_official("ffmpeg", root=self.root, approved=False,
                                     opener=self.opener, unpacker=self.unpacker)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.calls)

    def test_hash_error_cleans_download_and_preserves_previous_install(self):
        self.install()
        before = (self.root / "ffmpeg" / "ffmpeg.exe").read_bytes()
        self.archive = b"tampered"
        with self.assertRaisesRegex(Exception, "SHA-256"):
            self.install()
        self.assertEqual((self.root / "ffmpeg" / "ffmpeg.exe").read_bytes(), before)
        self.assertEqual({p.name for p in self.root.iterdir()}, {"ffmpeg"})

    def test_installed_program_files_are_untouched(self):
        self.install()
        self.assertTrue((self.root / "ffmpeg" / "ffmpeg.exe").is_file())
        # No shell command or OS installation procedure is ever invoked.
        source = (ROOT / "uygulama" / "MedyaBilesenResmi.py").read_text(encoding="utf-8")
        self.assertNotIn("subprocess.run", source)
        self.assertNotIn("msiexec", source)

    def test_reviewed_member_selection_never_accepts_path_traversal(self):
        self.assertFalse(official._member_match("ffmpeg", "../bin/ffmpeg.exe", "ffmpeg.exe"))
        self.assertFalse(official._member_match("ffmpeg", "/bin/ffmpeg.exe", "ffmpeg.exe"))
        self.assertTrue(official._member_match("ffmpeg", "ffmpeg-9.0.2/bin/ffmpeg.exe", "ffmpeg.exe"))
        self.assertTrue(official._member_match(
            "mkvtoolnix", "mkvtoolnix/doc/licenses/Boost-1.0.txt", "licenses--Boost-1.0.txt"))
        self.assertFalse(official._member_match("7zip", "x86/7z.exe", "7z.exe"))
        self.assertTrue(official._member_match("7zip", "x64/7z.exe", "7z.exe"))

    def test_official_redirect_rejects_untrusted_hosts(self):
        redirect = official._OfficialRedirect()
        for url in ("http://www.gyan.dev/ffmpeg/builds/redirect",
                    "https://untrusted.invalid/ffmpeg.7z",
                    "https://www.gyan.dev@untrusted.invalid/files/ffmpeg.7z"):
            with self.subTest(url=url):
                with self.assertRaises(official.ComponentInstallError):
                    redirect.redirect_request(None, None, 302, "redirect", {}, url)

    def test_no_foreign_download_urls(self):
        with self.assertRaises(official.ComponentInstallError):
            official._download("https://untrusted.invalid/tools.7z",
                               self.root / "unknown.7z", sha(b""), opener=self.opener)
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
