import os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
import ModernArayuz as U,ModernModuller as M,UygulamaAyarlari as S
from EksikBolumEkrani import MissingSourcePage
import _isolation

ROWS=[dict(kind='Dizi',match_status='Eşleşti',title='Law and Order SVU',year='',missing=[(28,3)],sample_release='Law.and.Order.SVU.S28E02.720p.10bit.WEBRip.2CH.x265-PSA',show_id=103,seasons=[28],imdb_rating='',imdb_status='',imdb_votes='',country='',completeness='1/2 bölüm',missing_text='S28E03',candidates=[])]

class MissingSourceUITests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=U.W.QApplication.instance() or U.W.QApplication([]);U.configure_app(cls.app)
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.root=Path(self.tmp.name);self.guards=[patch.object(S,'SETTINGS_FILE',self.root/'settings.json'),patch.object(U,'PROFILE_FILE',self.root/'profiles.json'),patch.object(U,'BASE',self.root),patch.object(M,'BASE',self.root)]
  for g in self.guards:g.start()
  self.w=U.MainWindow();self.w.show();self.app.processEvents()
 def tearDown(self):
  _isolation.drain(self.w);self.w.studio.path=None;self.w.review.reviews=[];self.w.close();self.w.deleteLater();self.app.processEvents()
  for g in reversed(self.guards):g.stop()
  self.tmp.cleanup()
 def result(self):return dict(rows=ROWS,cancelled=False,video_count=1,imdb_error='',warnings=[])
 def test_archive_and_search_are_inline_and_no_request_before_search(self):
  with patch.object(U.W.QDialog,'exec',side_effect=AssertionError('Unexpected dialog')),patch('EksikBolumKaynaklari.SourceClient.get',side_effect=AssertionError('No automatic search')):
   self.w.archive.show_analysis(self.root,self.result());self.assertEqual(self.w.current_menu,'Arşiv analizi');self.w.archive.missing_button.click();self.assertEqual(self.w.current_menu,'Eksik bölüm arama')
   page=self.w.stack.currentWidget().findChild(MissingSourcePage);self.assertIsInstance(page,MissingSourcePage);self.assertEqual(page.queue.rowCount(),1);self.assertFalse(page.open_button.isEnabled())
 def test_search_results_require_click_and_do_not_change_local_files(self):
  page=MissingSourcePage(self.w,ROWS,lambda:None);self.w.show_auxiliary('Eksik bölüm arama',page);page.packs.setChecked(False)
  source=self.root/'archive.mkv';source.write_bytes(b'unchanged')
  def fetch(url,cancel):return dict(url=url,html='<p><strong>Law.and.Order.SVU.S28E03.720p.10bit.WEBRip.2CH.x265-PSA</strong><a href="https://uploady.io/abc">UPLOADY</a></p>')
  with patch.object(page.client,'get',side_effect=fetch),patch.object(U.G.QDesktopServices,'openUrl',return_value=True) as opened:
   page.toggle();page.start();_isolation.drain(self.w);self.assertEqual(page.results.rowCount(),1);opened.assert_not_called();page.results.setCurrentCell(0,0);page.open_button.click();opened.assert_called_once()
  self.assertEqual(source.read_bytes(),b'unchanged');page.clear();self.assertEqual(page.results.rowCount(),0)
 def test_filter_toggle_and_missing_jobs_are_safe(self):
  page=MissingSourcePage(self.w,ROWS,lambda:None);self.w.show_auxiliary('Eksik bölüm arama',page);page.filter.setText('S01E01');page.toggle();self.assertEqual(page.queue.item(0,0).checkState(),U.C.Qt.CheckState.Unchecked)
  page.start();self.assertIsNone(self.w._task);self.assertIn('işaretleyin',page.status.text())
if __name__=='__main__':unittest.main()
