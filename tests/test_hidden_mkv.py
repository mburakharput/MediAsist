import os,sys,tempfile,unittest,subprocess,json
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
tempfile.tempdir=str(Path(__file__).resolve().parent)
import MKVIslem,KurtarmaV2

class HiddenMKVTests(unittest.TestCase):
 def test_log_can_be_disabled_without_changing_existing_log(self):
  with tempfile.TemporaryDirectory() as directory:
   folder=Path(directory);log=folder/'DiziAdlandirici_islem.log';log.write_text('existing\n',encoding='utf8')
   MKVIslem.write_log(folder,'TEST','sample.mkv','disabled',enabled=False)
   MKVIslem.safe_log(folder,'TEST','sample.mkv','disabled',enabled=False)
   self.assertEqual(log.read_text(encoding='utf8'),'existing\n')
   MKVIslem.write_log(folder,'TEST','sample.mkv','enabled')
   self.assertIn('enabled',log.read_text(encoding='utf8'))
 @unittest.skipUnless(os.name=='nt','Windows konsolu testi')
 def test_real_child_has_no_console_and_output_is_captured(self):
  result=MKVIslem.run([sys.executable,'-c','import ctypes; print(ctypes.windll.kernel32.GetConsoleWindow())'],timeout=10)
  self.assertEqual(result.returncode,0);self.assertEqual(result.stdout.strip(),'0')
 def test_failure_and_timeout_still_reach_the_caller(self):
  failed=subprocess.CompletedProcess(['mkvmerge'],2,stdout='',stderr='örnek araç hatası')
  with patch('MKVIslem.subprocess.run',return_value=failed):
   with self.assertRaisesRegex(RuntimeError,'örnek araç hatası'):MKVIslem.run(['mkvmerge'])
  with patch('MKVIslem.subprocess.run',side_effect=subprocess.TimeoutExpired('mkvmerge',1)):
   with self.assertRaises(subprocess.TimeoutExpired):MKVIslem.run(['mkvmerge'],1)
 @unittest.skipUnless(os.name=='nt','Windows konsolu testi')
 def test_recovery_probe_uses_no_window_and_preserves_result(self):
  with tempfile.TemporaryDirectory() as directory:
   p=Path(directory)/'sample.mkv';p.write_bytes(b'generated')
   data=dict(container=dict(recognized=True),tracks=[dict(type='video')])
   with patch('KurtarmaV2.subprocess.run',return_value=subprocess.CompletedProcess([],0,json.dumps(data),'')) as run:
    state,counts,_=KurtarmaV2.inspect_mkv(p,'mkvmerge')
   self.assertEqual(state,'YAPI_OKUNDU');self.assertEqual(counts,(1,0,0));self.assertTrue(run.call_args.kwargs['creationflags'] & subprocess.CREATE_NO_WINDOW)

if __name__=='__main__':unittest.main()
