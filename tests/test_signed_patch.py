import hashlib
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uygulama"))
from signed_patch import PatchError, verify_patch


class SignedPatchTests(unittest.TestCase):
    def setUp(self):
        self.config = {"asset_prefix": "MediAsist", "version": "2026.10.26.3", "signing_public_key": "00" * 32}
        self.data = b"print('not executed')\n"
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("uygulama/AltyaziOncekiBolumKalibi.py", self.data)
        self.archive = archive.getvalue()
        self.manifest = {
            "schema": 1, "app": "MediAsist", "base_version": "2026.10.26.3",
            "version": "2026.10.26.4",
            "archive_sha256": hashlib.sha256(self.archive).hexdigest(),
            "files": {"uygulama/AltyaziOncekiBolumKalibi.py": hashlib.sha256(self.data).hexdigest()},
        }

    def check(self, archive=None, manifest=None):
        data = json.dumps(manifest or self.manifest).encode("ascii")
        with patch("signed_patch.verify", return_value=True):
            return verify_patch(self.config, data, "00" * 64, self.archive if archive is None else archive)

    def test_verified_patch_does_not_execute_code(self):
        result = self.check()
        self.assertEqual(result["uygulama/AltyaziOncekiBolumKalibi.py"], self.data)

    def test_reject_changed_payload(self):
        with self.assertRaises(PatchError):
            self.check(archive=self.archive + b"x")

    def test_reject_path_traversal(self):
        manifest = dict(self.manifest, files={"../run.py": hashlib.sha256(self.data).hexdigest()})
        with self.assertRaises(PatchError):
            self.check(manifest=manifest)

    def test_reject_wrong_base_version(self):
        manifest = dict(self.manifest, base_version="2025.01.01.1")
        with self.assertRaises(PatchError):
            self.check(manifest=manifest)

    def test_reject_bad_signature(self):
        with patch("signed_patch.verify", return_value=False):
            with self.assertRaises(PatchError):
                verify_patch(self.config, json.dumps(self.manifest).encode("ascii"), "00" * 64, self.archive)


if __name__ == "__main__":
    unittest.main()
