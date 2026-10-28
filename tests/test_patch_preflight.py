"""Safety contract: updater/bootstrap modifications always need full installer."""
import importlib.util
import unittest
import io,json
from contextlib import redirect_stdout
from unittest.mock import patch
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


    def test_runtime_assets_and_dependencies_require_full_installer(self):
        allowed,blocked=mod.classify(['tasarim/logo.png','requirements.txt','paketleme/araclar/ffmpeg/ffmpeg.exe'])
        self.assertFalse(allowed);self.assertEqual(len(blocked),3)
    def test_case_variants_and_unsupported_module_names_are_blocked(self):
        allowed,blocked=mod.classify(['uygulama/Update_UI.py','uygulama/bad-name.py','uygulama/özel.py'])
        self.assertFalse(allowed);self.assertEqual(len(blocked),3)



    def test_deleted_module_requires_installer(self):
        allowed,blocked=mod.classify(['uygulama/Old.py'],deleted=['uygulama/Old.py'])
        self.assertFalse(allowed);self.assertEqual(blocked,['uygulama/Old.py'])
    def test_git_paths_are_null_delimited_and_renames_are_deletions(self):
        with patch.object(mod.subprocess,'check_output',return_value='D\0uygulama/Old.py\0A\0uygulama/New.py\0M\0tasarim/with\nnewline.png\0') as git:
            entries=mod.changed_entries('base','head')
        self.assertEqual(entries[0],('D','uygulama/Old.py'));self.assertEqual(entries[2][1],'tasarim/with\nnewline.png')
        self.assertIn('--no-renames',git.call_args.args[0]);self.assertIn('-z',git.call_args.args[0])
        self.assertNotIn('uygulama/',git.call_args.args[0])
    def test_malformed_git_result_is_rejected(self):
        for raw in ('M\0uygulama/A.py','M\0','Q\0uygulama/A.py\0'):
            with self.subTest(raw=raw),patch.object(mod.subprocess,'check_output',return_value=raw),self.assertRaises(ValueError):mod.changed_entries('base')
    def test_cli_blocks_file_limit_without_building_or_writing(self):
        entries=[('M',f'uygulama/Module{i}.py') for i in range(33)]
        with patch.object(mod,'changed_entries',return_value=entries),redirect_stdout(io.StringIO()) as out:
            code=mod.main(['--base-commit','base'])
        self.assertEqual(code,2);self.assertTrue(json.loads(out.getvalue())['patch_file_limit_exceeded'])
    def test_cli_allows_only_compatible_python_changes(self):
        with patch.object(mod,'changed_entries',return_value=[('M','uygulama/ModernArayuz.py'),('M','README.md')]),redirect_stdout(io.StringIO()) as out:
            code=mod.main(['--base-commit','base'])
        self.assertEqual(code,0);self.assertFalse(json.loads(out.getvalue())['full_installer_required'])
    def test_cli_reports_deleted_module_and_runtime_input(self):
        entries=[('D','uygulama/Old.py'),('M','requirements.txt')]
        with patch.object(mod,'changed_entries',return_value=entries),redirect_stdout(io.StringIO()) as out:code=mod.main(['--base-commit','base'])
        report=json.loads(out.getvalue());self.assertEqual(code,2);self.assertEqual(report['deleted_files'],['uygulama/Old.py']);self.assertIn('requirements.txt',report['requires_full_installer'])


    def test_type_changes_cannot_be_overlaid(self):
        with patch.object(mod,'changed_entries',return_value=[('T','uygulama/Module.py')]),redirect_stdout(io.StringIO()) as out:code=mod.main(['--base-commit','base'])
        self.assertEqual(code,2);self.assertIn('uygulama/Module.py',json.loads(out.getvalue())['requires_full_installer'])
    def test_windows_path_case_does_not_hide_runtime_changes(self):
        allowed,blocked=mod.classify(['UYGULAMA/update_ui.py','Requirements.txt','Tasarim/logo.png'])
        self.assertFalse(allowed);self.assertEqual(len(blocked),3)


if __name__=="__main__":unittest.main()
