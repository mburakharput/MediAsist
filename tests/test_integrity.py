import sys,unittest,tempfile,threading,hashlib,json,os
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
import DosyaButunlugu as D
class IntegrityTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.root=Path(self.tmp.name);self.media=self.root/'archive';self.media.mkdir()
 def tearDown(self):self.tmp.cleanup()
 def put(self,name,value):
  p=self.media/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(value);return p
 def test_different_names_same_content_and_equal_size_different_content(self):
  self.put('one.mkv',b'abcd');self.put('sub/two.bin',b'abcd');self.put('other.mkv',b'efgh');self.put('unique',b'123')
  r=D.scan(self.media);self.assertEqual(r['groups'],1);self.assertEqual({v['path'] for v in r['rows']},{'one.mkv','sub/two.bin'});self.assertEqual(r['hashed'],3)
 def test_hardlinks_not_separate_copies(self):
  p=self.put('one',b'data');q=self.put('two',b'data')
  # Model two directory entries sharing a physical identity (sandbox disallows creating hardlinks).
  entries=[(p,p.stat()),(q,p.stat())]
  with patch.object(D,'inventory',return_value=(self.media,entries,[])):
   self.assertEqual(D.scan(self.media)['groups'],0)
 def test_snapshot_comparison_and_moved_root(self):
  self.put('same',b'a');self.put('changed',b'b');self.put('missing',b'c');r=D.scan(self.media,'snapshot');self.assertTrue(r['complete'],r['errors']);p=self.root/'record.json';D.write_manifest(p,r);baseline=D.read_manifest(p)
  self.put('changed',b'z');(self.media/'missing').unlink();self.put('new',b'd');moved=self.root/'moved';self.media.rename(moved)
  r=D.scan(moved,'compare',baseline=baseline);self.assertEqual({v['path']:v['status'] for v in r['rows']},{'same':'Aynı','changed':'Değişmiş','missing':'Eksik','new':'Yeni dosya'})
 def test_cancelled_snapshot_not_saved(self):
  self.put('one',b'a');e=threading.Event();e.set();r=D.scan(self.media,'snapshot',e);self.assertTrue(r['cancelled'])
  with self.assertRaises(ValueError):D.write_manifest(self.root/'record.json',r)
 def test_read_errors_not_missing_and_no_snapshot(self):
  self.put('one',b'a');baseline=dict(files=[dict(path='one',size=1,sha256=hashlib.sha256(b'a').hexdigest())])
  with patch.object(D,'digest',side_effect=PermissionError('locked')):r=D.scan(self.media,'compare',baseline=baseline)
  self.assertEqual(r['rows'][0]['status'],'Okunamadı');self.assertFalse(r['complete'])
  with self.assertRaises(ValueError):D.write_manifest(self.root/'record.json',r)
 def test_changed_during_hash_rejected(self):
  p=self.put('one',b'a');original=D.signature;count=[0]
  def sig(s):
   count[0]+=1
   return original(s) if count[0]<4 else ('changed',)
  with patch.object(D,'signature',side_effect=sig):
   with self.assertRaises(ValueError):D.digest(p)
 def test_invalid_manifest_rejected(self):
  p=self.root/'record.json'
  for name in ['../escape','C:/escape','/escape','a\\b']:
   p.write_text(json.dumps(dict(format='MediAsist-SHA256-1',files=[dict(path=name,size=1,sha256='a'*64)])))
   with self.assertRaises(ValueError):D.read_manifest(p)
 def test_existing_record_and_media_unchanged(self):
  media=self.put('one',b'a');r=D.scan(self.media,'snapshot');self.assertTrue(r['complete'],r['errors']);p=self.root/'record.json';D.write_manifest(p,r);raw=p.read_bytes()
  with self.assertRaises(FileExistsError):D.write_manifest(p,r)
  self.assertEqual(p.read_bytes(),raw);self.assertEqual(media.read_bytes(),b'a');self.assertFalse(list(self.root.glob('.MediaSist*')))
if __name__=='__main__':unittest.main()
