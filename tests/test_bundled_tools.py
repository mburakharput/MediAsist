import os,sys,tempfile,unittest,threading,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'));tempfile.tempdir=str(Path(__file__).resolve().parent)
import BilesenYollari as B

class ResolverTests(unittest.TestCase):
    def test_bundle_wins_without_searching_system(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/'ffmpeg/ffprobe.exe';p.parent.mkdir();p.write_bytes(b'owned')
            with patch.object(B,'BUNDLED_ROOT',root),patch('shutil.which',side_effect=AssertionError('System tool lookup')):
                self.assertEqual(B.find_tool('ffprobe'),str(p));self.assertEqual(B.origin('ffprobe'),'Pakete dahil')
    def test_packaged_mode_missing_tool_never_uses_system(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(B,'BUNDLED_ROOT',Path(tmp)),patch.object(sys,'frozen',True,create=True),patch('shutil.which',side_effect=AssertionError('External dependency')):
            self.assertIsNone(B.find_tool('ffmpeg'));self.assertEqual(B.origin('ffmpeg'),'Paket eksik')
    def test_sevenzip_requires_decoder_dll(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(B,'BUNDLED_ROOT',Path(tmp)),patch.dict(os.environ,MEDIASIST_BUNDLED_ONLY='1'):
            folder=Path(tmp)/'7zip';folder.mkdir();(folder/'7z.exe').write_bytes(b'exe');self.assertIsNone(B.find_tool('7z'))
            (folder/'7z.dll').write_bytes(b'dll');self.assertEqual(B.find_tool('7z'),str(folder/'7z.exe'))
    def test_known_names_only_and_relocation(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(B,'BUNDLED_ROOT',Path(tmp)),patch.dict(os.environ,MEDIASIST_BUNDLED_ONLY='1'):
            self.assertIsNone(B.find_tool('../../foreign'))
            p=Path(tmp)/'mkvtoolnix/mkvmerge.exe';p.parent.mkdir();p.write_bytes(b'owned')
            from MKVIslem import find_mkvmerge
            from KurtarmaV2 import find_mkvmerge as recovery
            self.assertEqual(find_mkvmerge(),str(p));self.assertEqual(recovery(),str(p))
    def test_full_mode_missing_helpers_fail_closed_without_system_lookup(self):
        """A clean source checkout has no vendor EXEs; fail safely instead of
        requiring files that only the Windows packaging job can prepare."""
        from OtomatikSenkron import tools
        from RarArsiv import tools as rar_tools
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(B,'BUNDLED_ROOT',Path(tmp)), \
             patch.dict(os.environ,MEDIASIST_BUNDLED_ONLY='1'), \
             patch('shutil.which',side_effect=AssertionError('System tool lookup forbidden')):
            with self.assertRaisesRegex(FileNotFoundError,'Ses analizi bileşenleri eksik'):
                tools()
            rar=rar_tools()
            self.assertEqual(rar,dict(unrar=None,sevenzip=None,bsdtar=None))
            self.assertIsNone(B.find_tool('ffmpeg'))
            self.assertIsNone(B.find_tool('7z'))

    def test_full_mode_complete_private_paths_are_used_without_system_lookup(self):
        """Exercise both required groups in the clean-checkout case using
        synthetic files; a lone executable never counts as complete 7-Zip."""
        from OtomatikSenkron import tools
        from RarArsiv import tools as rar_tools
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('ffmpeg/ffmpeg.exe','ffmpeg/ffprobe.exe','7zip/7z.exe','7zip/7z.dll'):
                file=root/name;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(b'synthetic helper')
            with patch.object(B,'BUNDLED_ROOT',root), \
                 patch.dict(os.environ,MEDIASIST_BUNDLED_ONLY='1'), \
                 patch('shutil.which',side_effect=AssertionError('System tool lookup forbidden')):
                self.assertEqual(tools(),[str(root/'ffmpeg/ffmpeg.exe'),str(root/'ffmpeg/ffprobe.exe')])
                self.assertEqual(rar_tools(),dict(unrar=None,sevenzip=str(root/'7zip/7z.exe'),bsdtar=None))

    def test_prepared_private_helpers_execute_and_extract_real_rar(self):
        """Run a real binary smoke check when a verified tool set is prepared.
        Otherwise, verify clean-checkout fail-closed behavior without skipping
        the test or silently looking at Program Files."""
        from OtomatikSenkron import tools,command
        from RarArsiv import extract_rar,tools as rar_tools
        has_all=all(B.bundled_path(name) for name in ('ffmpeg','ffprobe','7z'))
        with patch.dict(os.environ,MEDIASIST_BUNDLED_ONLY='1'), \
             patch('shutil.which',side_effect=AssertionError('System tool lookup forbidden')):
            if has_all:
                paths=tools()
                self.assertTrue(all(str(B.BUNDLED_ROOT) in path for path in paths))
                self.assertIn(b'ffmpeg version',command([paths[0],'-version']))
                self.assertIn(str(B.BUNDLED_ROOT),rar_tools()['sevenzip'])
                with tempfile.TemporaryDirectory() as tmp:
                    _,files=extract_rar(Path(__file__).parent/'fixtures/rar/single.rar',Path(tmp)/'stage')
                    self.assertEqual(len(files),2)
            else:
                # Clean source checkout: test actual missing-group behavior.
                # The Windows full-bundle job prepares and executes real tools.
                missing=[name for name in ('ffmpeg','ffprobe','7z') if B.bundled_path(name) is None]
                self.assertGreater(len(missing),0)
                if 'ffmpeg' in missing or 'ffprobe' in missing:
                    with self.assertRaisesRegex(FileNotFoundError,'Ses analizi bileşenleri eksik'):
                        tools()
                if '7z' in missing:
                    self.assertIsNone(rar_tools()['sevenzip'])
                self.assertIsNone(rar_tools()['unrar'])
    def test_word_free_local_review(self):
        from OnarmaOnizleme import Review
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'local.srt';raw='1\n00:00:01,000 --> 00:00:04,000\nBu aciz bir örnektir.\n'.encode('utf8');p.write_bytes(raw)
            with patch('win32com.client.Dispatch',side_effect=AssertionError('Word must not start')),patch('win32com.client.DispatchEx',side_effect=AssertionError('Word must not start')):
                review=Review.load(p);self.assertTrue(any('âciz' in r.choices for r in review.proposals))
            self.assertEqual(p.read_bytes(),raw)

if __name__=='__main__':unittest.main()
