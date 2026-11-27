import os,sys,tempfile,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI
class ReferenceCompositionTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.tmp.cleanup)
  self.a=Path(self.tmp.name)/'a.srt';self.a.write_text('1\n00:00:01,000 --> 00:00:03,000\nÖrnek satır\n',encoding='utf8')
  self.window=UI.MainWindow();self.addCleanup(self.window.deleteLater);self.page=self.window.studio;self.page.add_paths([self.a]);self.window.navigate('Altyazı Stüdyosu');self.window.resize(1672,940);self.window.show()
  for _ in range(8):self.app.processEvents()
 def test_reference_geometry_and_all_three_disclosures(self):
  p=self.page;p.video_panel.path=self.a;p.video_panel.body.show();p.workbench.fit_preview(False)
  for _ in range(8):self.app.processEvents()
  self.assertEqual(p.workbench.orientation(),UI.C.Qt.Orientation.Horizontal)
  ratio=p.video_panel.width()/p.workbench.width();self.assertGreater(ratio,.43);self.assertLess(ratio,.51)
  self.assertLessEqual(p.video_panel.transport.height(),50)
  a=p.start.mapTo(p.row_editor,p.start.rect().center());b=p.text.mapTo(p.row_editor,p.text.rect().center());self.assertLessEqual(abs(a.y()-b.y()),2)
  ys=[w.mapTo(p,UI.C.QPoint(0,0)).y() for w in (p.transform_toggle,p.recap_toggle)]
  self.assertEqual(p.editor_layout.indexOf(p.ass_controls['toggle']),-1)
  self.assertIs(p.ass_controls['toggle'].parentWidget(),p.transform_body)
  self.assertFalse([button for button in p.findChildren(UI.W.QPushButton) if button.text()=='Uygula'])
  self.assertEqual(ys,sorted(ys));self.assertEqual(p.row_editor.fields[2],p.text)
 def test_transport_actions_keep_video_capture_and_speed(self):
  panel=self.page.video_panel;names=[a.text() for a in panel.transport_menu.actions()]
  for name in ('Satırı oynat','Başlangıcı al','Bitişi al','Video aç','Önizlemeyi kapat'):self.assertIn(name,names)
  with patch.object(panel.player,'setPlaybackRate') as rate:
   panel.speed_slider.setValue(110);rate.assert_called_with(1.1)
  self.assertEqual(self.a.read_text(encoding='utf8').splitlines()[-1],'Örnek satır')
 def test_narrow_file_bar_reflows_and_draft_survives(self):
  p=self.page;p.text.setPlainText('Taslak')
  self.window.resize(1080,820)
  for _ in range(10):self.app.processEvents()
  self.assertLessEqual(p.file_bar.height(),130)
  self.assertTrue(p.file_bar.grid.getItemPosition(p.file_bar.grid.indexOf(p.input_list))[0]==0)
  self.assertLess(self.window._reference_scale,1)
  self.assertEqual(p.workbench.orientation(),UI.C.Qt.Orientation.Horizontal)
  self.assertEqual(p.text.toPlainText(),'Taslak');self.assertFalse(p.video_panel.body.isVisible())
  self.assertFalse(self.window.nav['Altyazı Stüdyosu'].icon().isNull())

 def test_blank_row_buttons_are_next_to_format_controls_and_preserve_source(self):
  p=self.page;before=self.a.read_bytes()
  self.assertEqual(len(p.insert_row_buttons),2)
  self.assertFalse(p.transform_toggle.isChecked())
  for button in p.insert_row_buttons:self.assertTrue(button.isVisible());self.assertIs(button.parentWidget(),p.row_editor)
  p.insert_row_buttons[1].click();self.assertEqual(len(p.cues),2);self.assertEqual(self.a.read_bytes(),before)

 def test_resize_keeps_all_main_page_columns_and_editor_positions(self):
  p=self.page;before=self.a.read_bytes()
  for width in (1672,1080,1360):
   self.window.resize(width,940)
   for _ in range(8):self.app.processEvents()
  self.window.navigate('İsimlendirme');self.app.processEvents();self.window.adapt_layouts();self.app.processEvents()
  self.assertEqual(self.window.naming.content_split.direction(),UI.W.QBoxLayout.Direction.LeftToRight)
  self.window.navigate('Arşiv Düzenleyici');self.app.processEvents();self.window.adapt_layouts();self.app.processEvents()
  self.assertEqual(self.window.archive.content_split.direction(),UI.W.QBoxLayout.Direction.LeftToRight)
  self.window.navigate('Altyazı Stüdyosu');self.app.processEvents();self.window.adapt_layouts();self.app.processEvents()
  self.assertEqual(p.workbench.orientation(),UI.C.Qt.Orientation.Horizontal)
  self.assertEqual(p.file_bar.grid.getItemPosition(p.file_bar.grid.indexOf(p.input_list))[0],0)
  self.assertEqual(p.row_editor.grid.getItemPosition(p.row_editor.grid.indexOf(p.text))[:2],(2,2))
  self.assertEqual(self.a.read_bytes(),before)

 def test_editor_actions_align_with_format_and_insert_buttons(self):
  p=self.page
  for width in (1672,1080):
   self.window.resize(width,940)
   for _ in range(8):self.app.processEvents()
   baseline=p.format_action.mapTo(p.row_editor,UI.C.QPoint(0,p.format_action.height())).y()
   for button in [p.save_button]+p.insert_row_buttons:
    bottom=button.mapTo(p.row_editor,UI.C.QPoint(0,button.height())).y()
    self.assertLessEqual(abs(bottom-baseline),5)

 def test_ctrl_z_and_redo_use_committed_format_history(self):
  from PySide6 import QtTest
  p=self.page;p.text.setFocus();self.app.processEvents()
  p.format_action.choose('Kalın');self.assertIn('<b>',p.cues[0]['text'])
  QtTest.QTest.keyClick(p.text,UI.C.Qt.Key.Key_Z,UI.C.Qt.KeyboardModifier.ControlModifier)
  self.assertEqual(p.cues[0]['text'],'Örnek satır')
  QtTest.QTest.keyClick(p.text,UI.C.Qt.Key.Key_Y,UI.C.Qt.KeyboardModifier.ControlModifier)
  self.assertIn('<b>',p.cues[0]['text'])
 def test_ctrl_z_keeps_normal_pending_text_undo(self):
  from PySide6 import QtTest
  p=self.page;p.text.setFocus();p.text.moveCursor(UI.G.QTextCursor.MoveOperation.End)
  QtTest.QTest.keyClicks(p.text,'abc');self.assertTrue(p.text.toPlainText().endswith('abc'))
  QtTest.QTest.keyClick(p.text,UI.C.Qt.Key.Key_Z,UI.C.Qt.KeyboardModifier.ControlModifier)
  self.assertEqual(p.text.toPlainText(),'Örnek satır');self.assertEqual(p.cues[0]['text'],'Örnek satır')

 def test_dual_preview_shrinks_to_viewport_and_menus_have_no_heading_gap(self):
  p=self.page;before=self.a.read_bytes()
  second=self.a.with_name('b.srt');second.write_bytes(before)
  p.text.setPlainText('Taslak metin')
  p.add_paths([second]);workspace=self.window.studio_workspace
  self.assertIsNotNone(workspace.secondary)
  for page in workspace.editors:page.video_panel.path=self.a;page.workbench.fit_preview(True)
  for width in (1672,1360):
   self.window.resize(width,940)
   for _ in range(10):self.app.processEvents()
   self.window.adapt_layouts()
   for page,scroll in [(workspace.primary,workspace.primary_scroll),(workspace.secondary,workspace.secondary_scroll)]:
    bench=page.workbench
    self.assertTrue(bench.compact_preview)
    self.assertLessEqual(bench.width(),scroll.viewport().width(),str((bench.minimumWidth(),bench.maximumWidth(),page is workspace.primary,self.window._reference_fit_signature[:3])))
    self.assertGreater(bench.sizes()[0]/sum(bench.sizes()),.40)
    self.assertLess(bench.sizes()[0]/sum(bench.sizes()),.51)
    self.assertGreater(bench.sizes()[1]/sum(bench.sizes()),.49)
    self.assertFalse([w for w in page.row_editor.findChildren(UI.W.QLabel) if w.text() in ('Metin işlemi','Kapsam') and not w.isHidden()])
    self.assertTrue(self.window.shared_studio_tools.isAncestorOf(page.format_action))
  right=workspace.secondary;right.lines.setFocus()
  for _ in range(4):self.app.processEvents()
  self.assertIs(workspace.active,right)
  self.assertIn('b.srt',self.window.shared_studio_tools.target.text())
  self.assertTrue(right.format_action.isVisible());self.assertFalse(p.format_action.isVisible())
  right.format_action.choose('Kalın')
  self.assertIn('<b>',right.cues[0]['text']);self.assertNotIn('<b>',p.cues[0]['text'])
  from PySide6 import QtTest
  right.format_scope.setFocus();self.app.processEvents()
  QtTest.QTest.keyClick(right.format_scope,UI.C.Qt.Key.Key_Z,UI.C.Qt.KeyboardModifier.ControlModifier)
  self.assertEqual(right.cues[0]['text'],'Örnek satır')
  p.lines.setFocus()
  for _ in range(4):self.app.processEvents()
  self.assertIs(workspace.active,p);self.assertTrue(p.format_action.isVisible());self.assertFalse(right.format_action.isVisible())
  workspace.dual_toggle.setChecked(False)
  for _ in range(10):self.app.processEvents()
  self.assertFalse(p.workbench.compact_preview)
  self.assertIs(p.insert_row_buttons[0].parentWidget(),p.row_editor)
  self.assertFalse(self.window.shared_studio_tools.isVisible())
  self.assertEqual(self.a.read_bytes(),before);self.assertEqual(second.read_bytes(),before)

 def test_warning_icon_replaces_status_column_without_changing_subtitles(self):
  p=self.page;before=self.a.read_bytes()
  p.cues=[dict(start=1000,end=3000,text='Normal satır'),dict(start=2500,end=4000,text='Çakışan satır')]
  p.render()
  self.assertEqual(p.lines.columnCount(),4)
  self.assertEqual(p.lines.horizontalHeaderItem(3).text(),'METİN')
  self.assertTrue(any(not p.lines.item(row,0).icon().isNull() for row in range(2)))
  self.assertTrue(any('Uyarı:' in p.lines.item(row,0).toolTip() for row in range(2)))
  p.cues=[dict(start=1000,end=3000,text='Normal satır')];p.render()
  self.assertTrue(p.lines.item(0,0).icon().isNull())
  self.assertNotIn('Uyarı:',p.lines.item(0,0).toolTip())
  self.assertEqual(self.a.read_bytes(),before)
