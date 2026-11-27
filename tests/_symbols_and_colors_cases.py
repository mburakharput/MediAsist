import os,sys,tempfile,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as UI
from AltyaziBicimIslemleri import ACTION_GROUPS,COLOR_VALUES,SYMBOLS,format_color,transform
class SymbolAndColorTests(unittest.TestCase):
 def test_cleanup_actions_are_in_their_related_groups(self):
  self.assertIn('Biçimi kaldır',ACTION_GROUPS['Yazı biçimi']);self.assertIn('Konumu kaldır',ACTION_GROUPS['Ekran konumu'])
  self.assertNotIn('Biçimi kaldır',ACTION_GROUPS.get('Temizleme',()))
 def test_note_names_and_old_aliases(self):
  self.assertIn('Nota ♪',ACTION_GROUPS['İşaretler']);self.assertIn('Çift nota ♫',ACTION_GROUPS['İşaretler'])
  self.assertNotIn('Müzik ♪',ACTION_GROUPS['İşaretler'])
  self.assertEqual(transform('Söz','Nota ♪'),transform('Söz','Müzik ♪'))
 def test_punctuation_belongs_to_marks_only(self):
  for action in ('Üç nokta …','Yıldız ★','Ve &'):
   self.assertIn(action,ACTION_GROUPS['İşaretler']);self.assertNotIn(action,ACTION_GROUPS['Simgeler'])
  self.assertEqual(transform('AB','Ve &',1,1),'A&B')
 def test_every_color_supports_all_font_styles_without_changing_other_words(self):
  for color in list(COLOR_VALUES.values())+['#a1b2c3']:
   for bold,italic in ((False,False),(True,False),(False,True),(True,True)):
    result=format_color('Ön seçili son',color,3,9,bold,italic)
    self.assertTrue(result.startswith('Ön '));self.assertTrue(result.endswith(' son'));self.assertIn('color="'+color+'"',result)
    self.assertEqual('<b>' in result,bold);self.assertEqual('<i>' in result,italic)
  with self.assertRaises(ValueError):format_color('x','#fff\" bad')
class SymbolAndColorUITests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=UI.W.QApplication.instance() or UI.W.QApplication([])
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'tests');self.addCleanup(self.tmp.cleanup)
  self.path=Path(self.tmp.name)/'a.srt';self.path.write_text('1\n00:00:01,000 --> 00:00:03,000\nMerhaba dünya\n',encoding='utf-8')
  self.window=UI.MainWindow();self.addCleanup(self.window.deleteLater);self.p=self.window.studio;self.p.add_paths([self.path])
 def test_symbol_inserts_at_cursor_instead_of_replacing_table_row(self):
  cursor=self.p.text.textCursor();cursor.setPosition(7);self.p.text.setTextCursor(cursor)
  self.p.format_action.choose('Ve &');self.assertEqual(self.p.cues[0]['text'],'Merhaba& dünya')
  self.p.undo();self.assertEqual(self.p.cues[0]['text'],'Merhaba dünya')
 def test_custom_color_combines_bold_italic_on_selected_words(self):
  picker=self.p.format_action;picker.color_bold.setChecked(True);picker.color_italic.setChecked(True)
  cursor=self.p.text.textCursor();cursor.setPosition(8);cursor.setPosition(13,UI.G.QTextCursor.MoveMode.KeepAnchor);self.p.text.setTextCursor(cursor)
  with patch.object(UI.W.QColorDialog,'getColor',return_value=UI.G.QColor('#e12345')):picker.choose_custom_color()
  self.assertEqual(self.p.cues[0]['text'],'Merhaba <i><b><font color="#e12345">dünya</font></b></i>')
 def test_unicode_cursor_does_not_split_emoji_when_inserting_symbol(self):
  self.p.text.setPlainText('😀 Türkçe');self.p.commit()
  cursor=self.p.text.textCursor();cursor.setPosition(2);self.p.text.setTextCursor(cursor)
  self.p.format_action.choose('Yıldız ★');self.assertEqual(self.p.cues[0]['text'],'😀★ Türkçe')
 def test_custom_color_cancel_leaves_source_unchanged(self):
  before=self.path.read_bytes()
  with patch.object(UI.W.QColorDialog,'getColor',return_value=UI.G.QColor()):self.p.format_action.choose_custom_color()
  self.assertEqual(self.path.read_bytes(),before)
