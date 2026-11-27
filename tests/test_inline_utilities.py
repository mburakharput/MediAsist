import os,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'uygulama'))
from PySide6 import QtWidgets as W
import ModernArayuz as U,ModernModuller as M,UygulamaAyarlari as S

class InlineUtilityTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([]);U.configure_app(cls.app)
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.folder=Path(self.temp.name)
  self.guards=[patch.object(S,'SETTINGS_FILE',self.folder/'settings.json'),patch.object(U,'PROFILE_FILE',self.folder/'profiles.json'),patch.object(U,'BASE',self.folder),patch.object(M,'BASE',self.folder)]
  for g in self.guards:g.start()
  self.w=U.MainWindow();self.w.show();self.app.processEvents()
 def tearDown(self):
  self.w.studio.path=None;self.w.review.reviews=[];self.w.close();self.w.deleteLater();self.app.processEvents()
  for g in reversed(self.guards):g.stop()
  self.temp.cleanup()
 def find_button(self,text):return next(b for b in self.w.stack.currentWidget().findChildren(W.QAbstractButton) if b.text()==text or b.accessibleName()==text)
 def wait_for_component_scan(self):
  deadline=time.monotonic()+3
  while time.monotonic()<deadline and getattr(self.w,'_component_status_tasks',[]):
   self.app.processEvents();time.sleep(.005)
  self.assertFalse(getattr(self.w,'_component_status_tasks',[]))
 def test_settings_is_inline_cancel_does_not_save(self):
  self.w.navigate('MKV Merkezi');original=self.w.mkv
  with patch.object(W.QDialog,'exec',side_effect=AssertionError('Separate window')):self.w.show_settings()
  self.assertEqual(self.w.current_menu,'Ayarlar');self.assertEqual(self.w.stack.currentWidget(),self.w.aux_wrappers['Ayarlar'])
  theme=next(c for c in self.w.stack.currentWidget().findChildren(W.QComboBox) if c.findText('Koyu')>=0);theme.setCurrentText('Koyu')
  self.find_button('Geri').click();self.assertEqual(self.w.current_menu,'MKV Merkezi');self.assertIs(self.w.mkv,original);self.assertEqual(self.w.preferences['theme'],'Açık');self.assertFalse(S.SETTINGS_FILE.exists())
 def test_settings_saves_explicitly_and_reopening_does_not_grow_stack(self):
  self.w.show_settings();self.w.show_settings();self.assertEqual(self.w.stack.count(),len(self.w.pages)+1)
  theme=next(c for c in self.w.stack.currentWidget().findChildren(W.QComboBox) if c.findText('Koyu')>=0);theme.setCurrentText('Koyu')
  self.find_button('Kaydet ve uygula').click();self.assertEqual(S.load()['theme'],'Koyu');self.assertEqual(self.w.preferences['theme'],'Koyu');S.apply_theme('Açık')
 def test_components_is_inline_refresh_and_back(self):
  with patch.object(W.QDialog,'exec',side_effect=AssertionError('Separate window')):self.w.show_installation_status()
  self.wait_for_component_scan()
  self.assertEqual(self.w.current_menu,'Bileşenler');
  with patch.object(self.w,'add_media_inputs',side_effect=AssertionError('Utility page must not import files')):self.assertFalse(self.w.handle_dropped_paths(['ignored.mkv']))
  view=self.w.stack.currentWidget().findChild(W.QTableWidget);self.assertGreater(view.rowCount(),7)
  self.find_button('Bileşenleri tara').click();self.find_button('Geri').click();self.assertEqual(self.w.current_menu,'İsimlendirme')
 def test_analysis_explains_preview_and_pressed_color(self):
  b=self.w.naming.command_buttons['Analiz et'];self.assertEqual(b.text(),'Bölüm ve teknik bilgileri bul');self.assertIn('Onayla ve uygula',b.toolTip());self.assertIn('QPushButton#primary:pressed',self.app.styleSheet())
if __name__=='__main__':unittest.main()
