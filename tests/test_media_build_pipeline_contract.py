"""Source-only regression for the actual MediAsist EXE and optional installer path."""
from __future__ import annotations
import importlib.util
from importlib import metadata
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
module = importlib.util.spec_from_file_location(
    "media_preflight", ROOT / "packaging/verify_media_build_dependencies.py"
)
preflight = importlib.util.module_from_spec(module)
module.loader.exec_module(preflight)


class MediaBuildPipelineTests(unittest.TestCase):
    def test_missing_py7zr_and_wrong_versions_block_build(self):
        def wrong(package):
            return "0.0.0" if package == "py7zr" else "6.22.3"
        with self.assertRaisesRegex(RuntimeError, "py7zr"):
            preflight.verify(get_version=wrong, importer=lambda name: object())
        def not_installed(package):
            raise metadata.PackageNotFoundError(package)
        with self.assertRaisesRegex(RuntimeError, "not installed"):
            preflight.verify(get_version=not_installed,
                             importer=lambda name: object())

    def test_reviewed_packages_have_frozen_imports(self):
        requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        spec = (ROOT / "paketleme/MediAsist.spec").read_text(encoding="utf-8")
        build = (ROOT / "build-windows.ps1").read_text(encoding="utf-8")
        self.assertIn("py7zr==1.1.4", requirements)
        self.assertIn("collect_submodules('py7zr')", spec)
        self.assertIn("verify_media_build_dependencies.py", build)
        self.assertIn("packaging\\smoke_windows.py", build)
        self.assertIn("paketleme\\MediAsist.spec", build)
        self.assertNotIn("ISCC", build)

    def test_default_ci_build_uses_lightweight_exe_not_setup(self):
        build = (ROOT / "packaging/build_windows.py").read_text(encoding="utf-8")
        ci = (ROOT / ".github/workflows/windows.yml").read_text(encoding="utf-8")
        self.assertIn("'--legacy-setup' not in sys.argv", build)
        self.assertIn("str(ROOT/'build-windows.ps1')", build)
        self.assertIn("Build lightweight candidate EXE", ci)
        self.assertNotIn("python packaging/upgrade_windows.py", ci)

    def test_both_smoke_paths_and_installation_choice_preserve_optional_tools(self):
        smoke = (ROOT / "packaging/smoke_windows.py").read_text(encoding="utf-8")
        source = (ROOT / "uygulama/Baslat.py").read_text(encoding="utf-8")
        setup = (ROOT / "packaging/setup.iss").read_text(encoding="utf-8")
        ui = (ROOT / "uygulama/ModernArayuz.py").read_text(encoding="utf-8")
        self.assertIn("--dogrula-hafif", smoke)
        self.assertIn("--dogrula-hafif", source)
        self.assertIn("--bilesen-kurulum", setup)
        self.assertIn("--bilesen-kurulum", ui)
        component_ui = (ROOT / "uygulama/ModernModuller.py").read_text(encoding="utf-8")
        self.assertIn("if prompt_missing and lightweight_build():", component_ui)
        self.assertIn("owner.confirm('Eksik medya araçları'", component_ui)
        self.assertIn("available=[group for group in missing if group in OFFICIAL]", component_ui)
        self.assertIn("install_official(group,approved=True)", component_ui)
        self.assertIn("ComponentChoice.Values[1] := True", setup)
        self.assertIn("PreliminaryMissingTools", setup)
        self.assertIn("InstallComponentsNow", setup)
        self.assertIn("InstallComponentsLater", setup)
        self.assertIn("nowait postinstall skipifsilent", setup)

    def test_new_component_tests_are_mandatory_on_pr(self):
        workflow = (ROOT / ".github/workflows/windows.yml").read_text(encoding="utf-8")
        for test in (
            "test_official_media_install.py",
            "test_private_media_component_location.py",
            "test_lightweight_component_integration.py",
            "test_component_python_sources.py",
            "test_media_build_pipeline_contract.py",
        ):
            self.assertIn(test, workflow)
        self.assertIn("Build lightweight MediAsist EXE on PR", workflow)
        self.assertIn("python packaging/smoke_official_media.py", workflow)
        self.assertIn("Verify actual pinned vendor archives", workflow)


if __name__ == "__main__":
    unittest.main()
