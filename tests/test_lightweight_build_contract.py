"""Source-only checks for required versioned lightweight EXE build contract."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "packaging" / "prepare_exe_version.py"
spec = importlib.util.spec_from_file_location("mediasist_version_build", MODULE)
version_build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(version_build)


class BuildContractTests(unittest.TestCase):
    def test_version_validation(self):
        for valid in ("1.0.0", "2026.10.28.2", "0.0.0"):
            with self.subTest(value=valid):
                self.assertEqual(len(version_build.validate_version(valid)), 4)
        for invalid in ("", "v1.0.0", "1.0", "1.0.0.0.0", "../1.0.0",
                        "1.0.99999", "1.01.0", "1.0.0-beta"):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                version_build.validate_version(invalid)

    def test_exe_and_embedded_app_versions_are_consistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "uygulama").mkdir()
            (root / "paketleme").mkdir()
            (root / "release-config.json").write_text(json.dumps({
                "version": "0.0.1", "asset_prefix": "MediAsist",
                "signing_public_key": "x" * 64, "repository": "existing",
                "tag_prefix": "MediAsist-v",
            }))
            (root / "paketleme" / "surum.json").write_text(json.dumps({
                "version": "0.0.1", "sources": {}
            }))
            (root / "uygulama" / "Baslat.py").write_text("print('hello')")
            resource = root / "build" / "version.txt"
            version_build.prepare(root, "2026.10.28.2", resource)
            generated = (root / "uygulama" / "update_config.py").read_text()
            manifest = json.loads((root / "paketleme" / "surum.json").read_text())
            value = resource.read_text()
            self.assertIn("'version': '2026.10.28.2'", generated)
            self.assertEqual(manifest["version"], "2026.10.28.2")
            self.assertIn("ProductVersion', '2026.10.28.2'", value)
            self.assertIn("filevers=(2026, 10, 28, 2)", value)
            self.assertIn("Baslat.py", " ".join(manifest["sources"]))

    def test_all_build_consumers_expect_flat_dist_layout(self):
        spec = (ROOT / "paketleme" / "MediAsist.spec").read_text(encoding="utf-8")
        builder = (ROOT / "build-windows.ps1").read_text(encoding="utf-8")
        setup = (ROOT / "packaging" / "setup.iss").read_text(encoding="utf-8")
        smoke = (ROOT / "packaging" / "smoke_windows.py").read_text(encoding="utf-8")
        ci_build = (ROOT / "packaging" / "build_windows.py").read_text(encoding="utf-8")
        self.assertIn("name='.'", spec)
        self.assertIn("$output = $dist", builder)
        self.assertIn("Join-Path $output 'MediAsist.exe'", builder)
        self.assertIn("package=ROOT/'dist'", ci_build)
        self.assertIn("ROOT/'dist/MediAsist.exe'", smoke)
        self.assertIn(r'Source: "..\\dist\\*"', setup)
        self.assertNotIn("MediAsist-Tasinabilir", spec+builder+setup+smoke+ci_build)
        self.assertNotIn("MediAsist-Tasinabilir", (ROOT / "paketleme" / "README.md").read_text(encoding="utf-8"))

    def test_windows_build_map_has_flat_entrypoint(self):
        details = json.loads((ROOT / "windows-build.json").read_text(encoding="utf-8"))
        self.assertEqual(details["executable"], "MediAsist.exe")
        self.assertEqual(details["default_mode"], "lightweight")
        self.assertFalse(details["setup_generated"])

    def test_root_powershell_build_is_lightweight_and_never_runs_inno(self):
        script = (ROOT / "build-windows.ps1").read_text(encoding="utf-8")
        self.assertIn("[string]$Version", script)
        self.assertIn("$env:MEDIASIST_LIGHTWEIGHT_BUILD = '1'", script)
        self.assertIn("prepare_exe_version.py", script)
        self.assertIn("PyInstaller", script)
        self.assertNotIn("ISCC", script)
        self.assertNotIn("setup.iss", script)
        details = json.loads((ROOT / "windows-build.json").read_text(encoding="utf-8"))
        self.assertEqual(details["executable"], "MediAsist.exe")
        self.assertEqual(details["default_mode"], "lightweight")
        self.assertFalse(details["setup_generated"])


if __name__ == "__main__":
    unittest.main()
