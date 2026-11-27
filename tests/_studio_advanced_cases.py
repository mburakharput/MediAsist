import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
import copy
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'_runtime'),str(ROOT/'uygulama')]
tempfile.tempdir=str(Path(__file__).resolve().parent)
from AltyaziAraclari import *
import _isolation
import ModernArayuz as UI
import ModernModuller as Modules
import StudioAraclari as Tools

class TransformationTests(unittest.TestCase):
    def setUp(self):self.cues=[dict(start=1000,end=2000,text='Birinci cümle.'),dict(start=4000,end=5000,text='İkinci cümle.')]
    def test_two_points_and_no_mutation(self):
        before=copy.deepcopy(self.cues);after=two_points(self.cues,1000,2000,4000,8000)
        self.assertEqual(after[0]['start'],2000);self.assertEqual(after[1]['start'],8000);self.assertEqual(after[0]['end'],4000);self.assertEqual(self.cues,before)
    def test_bad_anchors_and_negative_output(self):
        for anchors in [(1000,0,1000,3000),(1000,3000,2000,2000),(4000,0,5000,1000)]:
            with self.assertRaises(ValueError):two_points(self.cues,*anchors)
    def test_fps_ratio_and_fractional_input(self):
        self.assertEqual(fps_convert(self.cues,'24','25')[1]['start'],3840)
        self.assertEqual(fps_convert(self.cues,'24000/1001','24000/1001'),self.cues)
        for rate in ['0','NaN','1/0','250','-24']:
            with self.assertRaises(ValueError):fps_convert(self.cues,rate,'25')
    def test_line_wrap_keeps_words_speakers_and_markup(self):
        cues=[dict(start=0,end=2000,text='- Merhaba bugün burada çok güzel bir gün geçiriyoruz.\n- Evet ben de aynı şeyi düşünüyorum.'),dict(start=3000,end=4000,text='<i>Bu biçimli metin olduğu gibi korunmalı.</i>')]
        result=line_wrap(cues,25)
        self.assertEqual(re.sub(r'\s+',' ',result[0]['text']),re.sub(r'\s+',' ',cues[0]['text']))
        self.assertEqual(sum(line.startswith('-') for line in result[0]['text'].splitlines()),2)
        self.assertEqual(result[1],cues[1])
        long=copy.deepcopy(self.cues);long[0]['text']='uzunsözcük'*15
        self.assertEqual(line_wrap(long,20)[0]['text'],long[0]['text'])
    def test_replace_scope_word_boundaries_and_literal_replacement(self):
        cues=[dict(start=0,end=1000,text='<i>bu bir ev, evler değil.</i>'),dict(start=2000,end=3000,text='ev')]
        result=replace_text(cues,'ev',r'\1',whole_word=True,indices={0})
        self.assertEqual(result[0]['text'],r'<i>bu bir \1, evler değil.</i>');self.assertEqual(result[1],cues[1])
        self.assertEqual(replace_text(cues,'i','X')[0]['text'][:3],'<i>')
    def test_structural_replacements_rejected(self):
        for search,replacement in [('', 'x'),('Birinci cümle.',''),('Birinci','a\n\nb'),('Birinci','-->')]:
            with self.assertRaises(ValueError):replace_text(self.cues,search,replacement)
    def test_insert_gap_boundaries_and_diffs(self):
        result=insert_text(self.cues,2200,3700,'Kendi metnim.',200)
        self.assertEqual(len(result),3);self.assertEqual(result[1]['text'],'Kendi metnim.')
        rows=differences(self.cues,result);self.assertEqual(len(rows),1);self.assertIsNone(rows[0][0]);self.assertEqual(rows[0][1],1)
        for start,end,gap in [(1900,2400,0),(2000,4000,1),(2100,3800,300)]:
            with self.assertRaises(ValueError):insert_text(self.cues,start,end,'metin',gap)
    def test_time_limit_and_types(self):
        for cue in [dict(start=-1,end=1000,text='x'),dict(start=True,end=1000,text='x'),dict(start=0,end=MAX_TIME+1,text='x')]:
            with self.assertRaises(ValueError):validate_cues([cue])

class StudioAndLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([]);UI.configure_app(cls.app)
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.patches=[patch.object(UI,'PROFILE_FILE',self.root/'profiles.json'),patch.object(Modules,'BASE',self.root)]
        for p in self.patches:p.start()
        self.window=UI.MainWindow();self.window.show();self.app.processEvents();self.page=self.window.studio
        self.source=self.root/'demo.srt';self.source.write_text('1\n00:00:01,000 --> 00:00:02,000\nBirinci cümle.\n\n2\n00:00:04,000 --> 00:00:05,000\nİkinci cümle.\n',encoding='utf8');self.page.load_path(self.source)
    def tearDown(self):
        self.window.review.reviews=[];self.page.path=None;self.window.close();self.window.deleteLater();self.app.processEvents()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def test_preview_cancel_apply_undo_redo(self):
        original=copy.deepcopy(self.page.cues);after=fps_convert(original,'24','25')
        with patch.object(UI.W.QDialog,'exec',return_value=UI.W.QDialog.DialogCode.Rejected):self.assertFalse(Tools.preview(self.page,'Test',after))
        self.assertEqual(self.page.cues,original)
        with patch.object(UI.W.QDialog,'exec',return_value=UI.W.QDialog.DialogCode.Accepted):self.assertTrue(Tools.preview(self.page,'Test',after))
        self.assertEqual(self.page.cues,after);self.page.undo();self.assertEqual(self.page.cues,original);self.page.redo();self.assertEqual(self.page.cues,after)
        self.assertIn('Birinci',self.source.read_text(encoding='utf8'))
    def test_pending_edit_cancel_then_commit_on_row_change(self):
        self.page.text.setPlainText('Değiştirilen cümle.')
        with patch.object(UI.W.QMessageBox,'question',return_value=UI.W.QMessageBox.StandardButton.Cancel):self.page.lines.setCurrentCell(1,3)
        self.assertEqual(self.page.active_row,0);self.assertEqual(self.page.text.toPlainText(),'Değiştirilen cümle.')
        with patch.object(UI.W.QMessageBox,'question',return_value=UI.W.QMessageBox.StandardButton.Yes):self.page.lines.setCurrentCell(1,3)
        self.assertEqual(self.page.active_row,1);self.assertEqual(self.page.cues[0]['text'],'Değiştirilen cümle.')
    def test_new_edit_clears_redo_and_autosaves_source(self):
        self.page.text.setPlainText('Yeni cümle.')
        self.page.commit()
        self.assertFalse(self.page.is_dirty())
        self.assertIn('Yeni cümle.',self.source.read_text(encoding='utf8'))
        self.page.undo()
        self.assertFalse(self.page.is_dirty())
        self.assertIn('Birinci cümle.',self.source.read_text(encoding='utf8'))
        self.page.redo()
        self.assertFalse(self.page.is_dirty())
        self.assertIn('Yeni cümle.',self.source.read_text(encoding='utf8'))
        self.page.save()
        self.assertFalse(self.page.is_dirty())
        self.page.undo()
        self.assertFalse(self.page.is_dirty())
        self.page.text.setPlainText('Başka cümle.')
        self.page.commit()
        self.assertEqual(self.page.future,[])
    def test_editor_minimum_size_prevents_table_overlap(self):
        self.window.navigate('Altyazı Stüdyosu')
        self.window.resize(980,640)
        self.app.processEvents()
        self.assertGreaterEqual(self.page.lines.minimumHeight(),220)
        self.assertEqual(self.page.preview_split.minimumHeight(),0)
        self.assertLessEqual(self.page.lines.mapTo(self.page,UI.C.QPoint(0,self.page.lines.height())).y(),self.page.start.mapTo(self.page,UI.C.QPoint(0,0)).y())
        self.assertEqual(self.page.editor_layout.sizeConstraint(), UI.W.QLayout.SizeConstraint.SetMinimumSize)
        self.assertEqual(self.page.recap_template.currentText(), 'Otomatik (mevcut ifadeyi koru)')

    def test_proofing_is_inside_shared_studio_workspace(self):
        self.assertEqual(self.window.studio_tabs.tabText(0),'Düzenleme')
        self.assertIs(self.window.studio_workspace.primary_host.widget(0),self.page)
        self.assertIs(self.window.studio_workspace.primary_host.widget(1),self.window.review)
        self.assertEqual(self.window.studio_tabs.indexOf(self.window.review),-1)

    def test_proofing_uses_already_added_srt(self):
        from OnarmaOnizleme import Review
        with patch.object(self.window,'run_task') as task:
            self.window.open_review()
        self.assertTrue(task.called)
        work,done=task.call_args.args
        class Cancel:
            def is_set(self):return False
        reviews=work(Cancel(),lambda _message:None)
        self.assertEqual([r.path for r in reviews],[self.source.resolve()])
        done(reviews)
        self.assertEqual([r.path for r in self.window.review.reviews],[self.source.resolve()])

    def test_remove_input_keeps_source_file(self):
        original=self.source.read_bytes()
        self.assertEqual(self.page.input_list.count(),1)
        self.page.remove_input()
        self.assertEqual(self.page.input_list.count(),0)
        self.assertEqual(self.page.cues,[])
        self.assertIsNone(self.page.path)
        self.assertEqual(self.source.read_bytes(),original)

    def test_remove_dirty_input_can_be_cancelled(self):
        self.page.text.setPlainText('Kaydedilmemiş taslak')
        with patch.object(self.window,'confirm',return_value=False):
            self.page.remove_input()
        self.assertEqual(self.page.input_list.count(),1)
        self.assertEqual(self.page.path,self.source)
        self.assertTrue(self.source.exists())

    def test_many_videos_scroll_to_last_and_preserve_position(self):
        naming=self.window.naming;paths=[]
        for i in range(1,41):
            path=self.root/f'Show.S01E{i:02}.720p.mkv';path.write_bytes(b'video');paths.append(path)
        naming.add_paths(paths);self.window.navigate('İsimlendirme');self.app.processEvents()
        scroll=naming.files.verticalScrollBar();self.assertGreater(scroll.maximum(),0);self.assertTrue(scroll.isVisible());self.assertGreater(naming.files.viewport().height(),150)
        last=naming.files.item(39,1);deadline=time.monotonic()+2
        while time.monotonic()<deadline and not naming.files.visualItemRect(last).intersects(naming.files.viewport().rect()):
            scroll.setValue(scroll.maximum());self.app.processEvents();time.sleep(.005)
        self.assertTrue(naming.files.visualItemRect(last).intersects(naming.files.viewport().rect()))
        previous=scroll.value();naming.refresh();self.app.processEvents();self.assertEqual(scroll.value(),previous)
        self.assertFalse(naming.fields.isVisible());self.assertTrue(naming.component_button.isVisible())
        self.assertLess(naming.component_summary.parentWidget().height(),150)
    def test_components_dialog_keeps_reordering_and_all_tools_visible(self):
        naming=self.window.naming;self.window.navigate('İsimlendirme');self.app.processEvents()
        with patch.object(naming.components_dialog,'exec',return_value=UI.W.QDialog.DialogCode.Accepted) as execute:naming.component_button.click();execute.assert_called_once()
        first=naming.fields.item(0).data(UI.C.Qt.ItemDataRole.UserRole);naming.fields.setCurrentRow(0);naming.move_field(1);self.assertEqual(naming.fields.item(1).data(UI.C.Qt.ItemDataRole.UserRole),first)
        self.window.navigate('Altyazı Stüdyosu');self.window.studio_tabs.setCurrentWidget(self.page);self.app.processEvents()
        self.page.transform_toggle.setChecked(True)
        self.app.processEvents()
        for control in self.page.advanced_buttons.values():self.assertTrue(control.isVisible());self.assertIsNone(control.menu())

if __name__=='__main__':unittest.main(verbosity=2)
