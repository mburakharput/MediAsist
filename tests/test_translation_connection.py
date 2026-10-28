import os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI
from AltyaziCeviriBaglantisi import Connection,ConnectionDialog,session,open_connection

class ConnectionTests(unittest.TestCase):
 def test_key_is_not_in_repr_and_invalid_input_is_rejected(self):
  self.assertNotIn('synthetic-secret',repr(Connection('gemini','synthetic-secret')))
  for args in [('other','key',''),('gemini','',''),('gemini','bad\nkey',''),('microsoft','key','https://other'),('gemini','key','west')]:
   with self.subTest(args=args),self.assertRaises(ValueError):Connection(*args)

class ConnectionUITests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
 def setUp(self):
  self.window=UI.MainWindow();self.window.resize(1672,940);self.window.navigate('Altyazı Stüdyosu');self.window.show();self.app.processEvents();self.page=self.window.studio
  self.addCleanup(self.window.deleteLater)
 def test_provider_drafts_password_and_cancel_keep_previous_session(self):
  old=Connection('gemini','previous-key');self.window._subtitle_translation_connection=old
  d=ConnectionDialog(self.page);self.addCleanup(d.deleteLater)
  self.assertEqual(d.key.echoMode(),UI.W.QLineEdit.EchoMode.Password)
  d.key.setText('new-gemini-key');d.provider.setCurrentIndex(1);d.key.setText('ms-key');d.region.setText('westeurope');d.provider.setCurrentIndex(0)
  self.assertEqual(d.key.text(),'new-gemini-key');d.reject();self.assertIs(session(self.window),old)
 def test_keep_and_forget_only_change_window_session(self):
  d=ConnectionDialog(self.page);self.addCleanup(d.deleteLater);d.provider.setCurrentIndex(1);d.key.setText('synthetic-ms-key');d.region.setText('westeurope')
  with patch('socket.create_connection',side_effect=AssertionError('Setup must not send requests')):d.keep_connection()
  self.assertEqual(session(self.window),Connection('microsoft','synthetic-ms-key','westeurope'))
  self.assertIn('Microsoft',self.page.translation_setup_button.toolTip())
  other=UI.MainWindow();self.addCleanup(other.deleteLater);self.assertIsNone(session(other))
  d.forget_connection();self.assertIsNone(session(self.window));self.assertEqual(d.key.text(),'');self.assertEqual(d._drafts,{})
 def test_invalid_key_stays_in_form_without_accepting(self):
  d=ConnectionDialog(self.page);self.addCleanup(d.deleteLater);d.keep_connection()
  self.assertIsNone(session(self.window));self.assertEqual(d.result(),0);self.assertIn('Anahtarı',d.status.text())
 def test_embedded_cancel_returns_to_studio_and_clears_draft(self):
  previous=self.window.stack.currentWidget();count=self.window.stack.count();capture={}
  def cancel():
   d=self.window._inline_panels[-1];capture['dialog']=d;capture['window']=d.isWindow();d.key.setText('discarded-key');d.reject()
  UI.C.QTimer.singleShot(0,cancel);open_connection(self.page)
  self.assertFalse(capture['window']);self.assertIsNone(session(self.window));self.assertEqual(capture['dialog'].key.text(),'')
  self.assertIs(self.window.stack.currentWidget(),previous);self.assertEqual(self.window.stack.count(),count)
 def test_dual_mode_has_one_visible_connection_button(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'tests') as folder:
   paths=[]
   for name in ('a.srt','b.srt'):
    p=Path(folder)/name;p.write_text('1\n00:00:01,000 --> 00:00:03,000\nÖrnek satır\n',encoding='utf-8');paths.append(p)
   self.page.add_paths(paths)
   for _ in range(8):self.app.processEvents()
   workspace=self.window.studio_workspace;right=workspace.secondary
   right.lines.setFocus()
   for _ in range(4):self.app.processEvents()
   self.assertTrue(right.translation_setup_button.isVisible());self.assertFalse(self.page.translation_setup_button.isVisible())
   self.assertTrue(self.window.shared_studio_tools.isAncestorOf(right.translation_setup_button))

if __name__=='__main__':unittest.main()
