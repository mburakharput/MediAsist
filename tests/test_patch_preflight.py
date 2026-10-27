"""Safety contract: updater/bootstrap modifications always need full installer."""
import importlib.util
import unittest
from pathlib import Path

MODULE=Path(__file__).resolve().parents[1]/"packaging"/"patch_preflight.py"
spec=importlib.util.spec_from_file_location("patch_preflight", MODULE)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class PatchPreflightTests(unittest.TestCase):
    def test_updater_requires_full_installer(self):
        allowed,blocked=mod.classify(["uygulama/update_ui.py","uygulama/ModernArayuz.py"])
        self.assertEqual(allowed,["uygulama/ModernArayuz.py"])
        self.assertEqual(blocked,["uygulama/update_ui.py"])
    def test_bootstrap_and_nested_module_cannot_be_patched(self):
        allowed,blocked=mod.classify(["uygulama/Baslat.py","uygulama/feature/module.py"])
        self.assertFalse(allowed)
        self.assertEqual(len(blocked),2)
    def test_docs_do_not_produce_patch_modules(self):
        self.assertEqual(mod.classify(["README.md","tests/test_ui.py"]),([],[]))
if __name__=="__main__":unittest.main()
