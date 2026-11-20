"""Source-only checks for required versioned lightweight EXE build contract."""
import importlib.util
import json
import sys
from pathlib import Path
import tempfile
import unittest
import zipfile
import subprocess
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'uygulama'))
from MedyaBilesenPinleri import PINNED_FILES, MINIMUM_VERSION
from MedyaBilesenleri import GROUPS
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
        self.assertIn(r'Source: "..\dist\*"', setup)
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


class PackPilotHandoffTests(unittest.TestCase):
    def test_local_zip_member_hashes_match_reviewed_build_manifest(self):
        dependency = json.loads((ROOT / "build-dependency.json").read_text(encoding="utf-8"))
        files = dependency["files"]
        for group in GROUPS:
            expected = {
                relative.split("/", 1)[1].replace("/", "--"): digest
                for relative, digest in files.items()
                if relative.startswith(group + "/")
            }
            self.assertEqual(PINNED_FILES[group], expected)
            self.assertTrue(MINIMUM_VERSION[group])

    def test_packpilot_receives_flat_dist_without_inno(self):
        mapping = json.loads((ROOT / "windows-build.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping["application"], "MediAsist")
        self.assertEqual(mapping["executable"], "MediAsist.exe")
        self.assertEqual(mapping["default_mode"], "lightweight")
        self.assertFalse(mapping["setup_generated"])
        spec = (ROOT / "paketleme" / "MediAsist.spec").read_text(encoding="utf-8")
        self.assertIn("name='.'", spec)
        ps = (ROOT / "build-windows.ps1").read_text(encoding="utf-8")
        self.assertIn("[string]$Version", ps)
        self.assertNotIn("ISCC.exe", ps)
        self.assertNotIn("setup.iss", ps)

    def test_direct_official_downloads_need_no_own_release_zip(self):
        from MedyaBilesenResmi import OFFICIAL, official_archive_url
        self.assertEqual(set(OFFICIAL), set(GROUPS))
        for group, plan in OFFICIAL.items():
            with self.subTest(group=group):
                self.assertTrue(official_archive_url(plan["url"]))
                self.assertEqual(len(plan["sha256"]), 64)
                self.assertNotIn("uygulama-guncellemeleri", plan["url"])
                self.assertTrue(MINIMUM_VERSION[group])

    def test_missing_online_catalog_fails_closed(self):
        from MedyaBilesenKurulumu import PINNED_CATALOG, ComponentInstallError, install_component
        self.assertEqual(PINNED_CATALOG, {})
        with self.assertRaises(ComponentInstallError):
            install_component("ffmpeg", approved=True)




SCRIPT = ROOT / "paketleme" / "AraclariHazirla.py"
spec = importlib.util.spec_from_file_location("mediasist_local_tools", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class LocalToolVersionTests(unittest.TestCase):
    def test_reports_actual_installed_version(self):
        result = subprocess.CompletedProcess(["7z", "i"], 0,
            stdout="7-Zip 26.05 (x64) : Copyright\n\n", stderr="")
        with patch.object(module.subprocess, "run", return_value=result) as runner:
            self.assertEqual(module.version_line(["7z", "i"]),
                             "7-Zip 26.05 (x64) : Copyright")
            self.assertEqual(runner.call_args.kwargs["timeout"], 20)

    def test_missing_version_is_an_error(self):
        result = subprocess.CompletedProcess(["ffmpeg", "-version"], 0,
            stdout="\n", stderr="")
        with patch.object(module.subprocess, "run", return_value=result):
            with self.assertRaises(RuntimeError):
                module.version_line(["ffmpeg", "-version"])

    def test_failed_tool_is_an_error(self):
        with patch.object(module.subprocess, "run",
                          side_effect=subprocess.CalledProcessError(1, "7z")):
            with self.assertRaises(subprocess.CalledProcessError):
                module.version_line(["7z", "i"])




SOURCE = ROOT / "paketleme" / "PaketiArsivle.py"
spec = importlib.util.spec_from_file_location("mediasist_zip_build", SOURCE)
archive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archive)

class FlatDistributionArchiveTests(unittest.TestCase):
    def setup_tree(self, tmp):
        root = Path(tmp)
        (root / "dist" / "_internal").mkdir(parents=True)
        (root / "paketleme").mkdir()
        (root / "paketleme" / "surum.json").write_text(json.dumps({"version": "1.2.3"}))
        (root / "dist" / "MediAsist.exe").write_bytes(b"synthetic exe")
        (root / "dist" / "_internal" / "runtime.dll").write_bytes(b"dll")
        return root

    def test_archive_has_flat_root_and_not_nested_app_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.setup_tree(tmp)
            with patch.object(archive, "ROOT", root), patch.object(archive, "BUNDLE", root / "dist"):
                archive.main()
            package = root / "release" / "MediAsist-1.2.3-Bagimsiz-Windows-x64.zip"
            self.assertTrue(package.is_file())
            with zipfile.ZipFile(package) as bundle:
                self.assertEqual(set(bundle.namelist()), {"MediAsist.exe", "_internal/runtime.dll"})
            self.assertTrue(package.with_suffix(".zip.sha256").is_file())
            self.assertFalse(list((root / "dist").glob("*.zip")))

    def test_private_data_blocks_archiving(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.setup_tree(tmp)
            (root / "dist" / "_internal" / "user.db").write_bytes(b"synthetic")
            with patch.object(archive, "ROOT", root), patch.object(archive, "BUNDLE", root / "dist"):
                with self.assertRaisesRegex(RuntimeError, "Kişisel veri"):
                    archive.main()
            self.assertFalse((root / "release" / "MediAsist-1.2.3-Bagimsiz-Windows-x64.zip").exists())

    def test_missing_exe_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.setup_tree(tmp)
            (root / "dist" / "MediAsist.exe").unlink()
            with patch.object(archive, "ROOT", root), patch.object(archive, "BUNDLE", root / "dist"):
                with self.assertRaises(RuntimeError):
                    archive.main()



if __name__ == "__main__":
    unittest.main()
