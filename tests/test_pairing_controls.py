import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uygulama'))
from PySide6 import QtWidgets as W
from AltyaziEsleme import selected_suffix,plan
from AltyaziEslemeEkrani import PairPage
from IceriAktarmaEkrani import import_inputs

class PairingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([])
    def setUp(self):
        (ROOT/'.test-temp').mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'.test-temp');self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.owner=W.QMainWindow();self.addCleanup(self.owner.deleteLater)
        self.owner.add_media_inputs=Mock();self.owner.show_plan=Mock(return_value=False);self.owner.confirm=Mock(return_value=False)
        self.page=PairPage(self.owner);self.addCleanup(self.page.deleteLater)
    def files(self,count=1):
        videos=[];subs=[]
        for i in range(1,count+1):
            v=self.root/f'Show.S01E{i:02}.mkv';v.write_bytes(b'synthetic video');videos.append(v)
            s=self.root/f'Show.S01E{i:02}.tr.forced.sdh.srt';s.write_bytes(b'synthetic subtitle');subs.append(s)
        return videos,subs
    def test_independent_suffix_switches(self):
        for language in (True,False):
            for forced in (True,False):
                for sdh in (True,False):
                    expected=('.tr' if language else '')+('.forced' if forced else '')+('.sdh' if sdh else '')
                    self.assertEqual(selected_suffix('Demo.tr.forced.sdh.srt',language,forced,sdh),expected)
    def test_legacy_plan_default_and_separate_forced_sdh(self):
        videos,subs=self.files()
        self.assertTrue(plan(videos,subs)[0]['target'].name.endswith('.tr.forced.sdh.srt'))
        self.assertEqual(plan(videos,subs,preserve=False)[0]['target'].name,'Show.S01E01.srt')
        self.assertEqual(plan(videos,subs,preserve=False,preserve_forced=True,preserve_sdh=False)[0]['target'].name,'Show.S01E01.forced.srt')
    def test_mixed_inputs_are_sorted_into_separate_areas(self):
        videos,subs=self.files(2)
        self.page.add_paths([subs[1],videos[0],subs[0],videos[1]])
        self.assertEqual(self.page.media.count(),2);self.assertEqual(self.page.grid.rowCount(),2)
        self.assertEqual(self.page.videos,videos);self.assertEqual(self.page.subtitles,subs)
    def test_each_checkbox_updates_the_live_plan(self):
        videos,subs=self.files();self.page.add_paths(videos+subs)
        self.page.forced.setChecked(False)
        self.assertTrue(self.page.rows[0]['target'].name.endswith('.tr.sdh.srt'))
        self.page.sdh.setChecked(False)
        self.assertTrue(self.page.rows[0]['target'].name.endswith('.tr.srt'))
        self.page.tags.setChecked(False)
        self.assertEqual(self.page.rows[0]['target'].name,'Show.S01E01.srt')
    def test_ten_videos_nine_subtitles_identifies_exact_missing_file(self):
        videos,subs=self.files(10);self.page.add_paths(videos+subs[:9])
        self.assertEqual(self.page.unmatched_videos,[videos[9]])
        self.assertIn('1 videonun eşleşen altyazısı yok',self.page.note.text())
        self.assertIn(videos[9].name,self.page.note.text())
        self.assertTrue(self.page.media.item(9).text().startswith('⚠'))
        self.page.apply();self.owner.confirm.assert_called_once();self.owner.show_plan.assert_not_called()
    def test_same_counts_do_not_hide_mismatched_names(self):
        videos,subs=self.files(2);wrong=self.root/'Other.S02E08.srt';wrong.write_bytes(b'synthetic')
        self.page.add_paths(videos+[subs[0],wrong])
        self.assertEqual(self.page.unmatched_videos,[videos[1]])
        self.assertIn('eşleşmesi belirsiz',self.page.note.text())
    def test_split_stretch_is_balanced_and_user_adjustable(self):
        self.page.resize(1200,700);self.page.show();self.app.processEvents()
        left,right=self.page.pair_split.sizes()
        self.assertGreater(left/(left+right),.35)
        self.assertGreater(right/(left+right),.35)
        self.assertFalse(self.page.pair_split.childrenCollapsible())
        for width in (900,1200):
            self.page.resize(width,700);self.app.processEvents();self.page.match_actions.reflow()
            self.assertEqual(self.page.match_actions._columns,2)
            self.assertEqual([self.page.match_actions.getItemPosition(self.page.match_actions.indexOf(w))[:2] for w in self.page.match_actions.controls],[(0,0),(0,1),(1,0),(1,1)])
    def test_mixed_folder_drop_opens_pairing_and_preserves_originals(self):
        videos,subs=self.files(2);owner=self.owner
        owner.studio=W.QWidget();owner.studio.add_paths=Mock();owner.studio_workspace=W.QWidget()
        owner.pairing=self.page;owner.studio_tabs=W.QTabWidget();owner.studio_tabs.addTab(owner.studio_workspace,'Studio');owner.studio_tabs.addTab(self.page,'Pair')
        owner.navigate=Mock();owner.run_task=lambda work,done:done(work(threading.Event(),lambda *args:None))
        import_inputs(owner,[self.root],'Altyazı Stüdyosu')
        self.assertIs(owner.studio_tabs.currentWidget(),self.page)
        self.assertEqual(self.page.videos,videos);self.assertEqual(self.page.subtitles,subs)
        self.assertTrue(all(p.exists() for p in videos+subs));owner.studio.add_paths.assert_not_called()

if __name__=='__main__':unittest.main()
