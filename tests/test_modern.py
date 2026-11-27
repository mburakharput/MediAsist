import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uygulama'))
if (ROOT/'_runtime').is_dir(): sys.path.insert(0,str(ROOT/'_runtime'))
tempfile.tempdir=str(Path(__file__).resolve().parent)
import _isolation
import ModernArayuz as UI
from AltyaziMotoru import read_srt,save_srt,millis,stamp,issues

class StudioEngineTests(unittest.TestCase):
    def test_time_validation(self):
        for value in [0,999,60000,3661001]: self.assertEqual(millis(stamp(value)),value)
        for value in ['00:70:00,000','-01:00:00,000','00:00:00']:
            with self.assertRaises(ValueError): millis(value)

    def test_srt_no_overwrite_source_change(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'example.srt'; source.write_text('1\n00:00:01,000 --> 00:00:02,000\nMerhaba dünya.\n',encoding='utf8')
            raw,cues=read_srt(source); cues[0]['text']='Yeni metin.'
            a=save_srt(source,raw,cues); b=save_srt(source,raw,cues)
            self.assertNotEqual(a,b); self.assertEqual(source.read_bytes(),raw)
            self.assertEqual(read_srt(a)[1][0]['text'],'Yeni metin.')
            source.write_bytes(b'changed')
            with self.assertRaises(ValueError): save_srt(source,raw,cues)

    def test_strict_parse_and_analysis(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'bad.srt'; source.write_text('not srt',encoding='utf8')
            with self.assertRaises(ValueError): read_srt(source)
        found=issues([dict(start=1000,end=5000,text='A'),dict(start=2000,end=2500,text='Uzun bir altyazı satırı.'*5)])
        self.assertIn('Zaman çakışması',found[0]); self.assertIn('Zaman çakışması',found[1]); self.assertIn('Hızlı okuma',found[1]); self.assertIn('Uzun satır',found[1])

    def test_empty_or_malformed_srt_blocks_are_never_silently_dropped(self):
        cases = (
            ('1\n00:00:01,000 --> 00:00:02,000\n', 'metni boş'),
            ('x\n00:00:01,000 --> 00:00:02,000\nMetin\n', 'sıra numarası'),
            ('1\n00:00:61,000 --> 00:00:62,000\nMetin\n', 'zaman kodu'),
            ('1\n00:00:01,000 --> 00:00:02,000\nBir\n\n1\n00:00:03,000 --> 00:00:04,000\nİki\n', 'yineleniyor'),
        )
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'strict.srt'
            for contents, expected in cases:
                with self.subTest(expected=expected):
                    raw = contents.encode('utf-8')
                    source.write_bytes(raw)
                    with self.assertRaisesRegex(ValueError, expected):
                        read_srt(source)
                    self.assertEqual(source.read_bytes(), raw)

    def test_utf8_bom_roundtrip_keeps_all_cues(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'bom.srt'
            source.write_bytes('\ufeff1\n00:00:01,000 --> 00:00:02,000\nMerhaba\n'.encode('utf-8'))
            raw, cues = read_srt(source)
            saved = save_srt(source, raw, cues)
            self.assertEqual(read_srt(saved)[1][0]['text'], 'Merhaba')

class ModernUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=UI.W.QApplication.instance() or UI.W.QApplication([]); UI.configure_app(cls.app)

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.settings=patch.object(UI,'PROFILE_FILE',self.root/'profiles.json'); self.settings.start()
        self.window=UI.MainWindow(); self.window.show(); self.app.processEvents()

    def tearDown(self):
        self.window.studio.history=[]; self.window.close(); self.window.deleteLater(); self.app.processEvents(); self.settings.stop(); self.temp.cleanup()

    def test_all_navigation_buttons(self):
        self.assertFalse(self.window.windowIcon().isNull())
        self.assertTrue((UI.ASSETS/'tasarim'/'MediAsist.ico').is_file())
        for name,button in self.window.nav.items():
            button.click(); self.app.processEvents()
            page=self.window.pages[name]
            self.assertTrue(page.isVisible(),name); self.assertTrue(button.isChecked(),name)
            self.assertEqual(name,self.window.current_menu)

    def test_profile_reordering_and_reload(self):
        page=self.window.naming; first=page.fields.item(0).data(UI.C.Qt.ItemDataRole.UserRole)
        page.fields.setCurrentRow(0); page.move_field(1)
        self.assertEqual(page.fields.item(1).data(UI.C.Qt.ItemDataRole.UserRole),first)
        self.assertTrue(page.create_profile('Test profile')); self.assertTrue(UI.PROFILE_FILE.is_file())
        page.fields.item(1).setCheckState(UI.C.Qt.CheckState.Unchecked)
        page.load_profile(); self.assertIn(first,page.current()['fields'])

    def test_real_operation_and_companion(self):
        source=self.root/'Show.S01E01.Pilot.1080p.mkv'; source.write_bytes(b'video')
        subtitle=source.with_name(source.stem+'.tr.srt'); subtitle.write_bytes(b'subtitle')
        page=self.window.naming; page.folder.setCurrentText('Klasörleme yok'); page.separator.setCurrentText(' - '); page.subtitles.setChecked(True)
        page.add_paths([source]); self.assertEqual(len(page.rows),1); self.assertEqual(page.rows[0]['error'],'')
        selected,jobs=page.jobs(); self.assertEqual(len(jobs),2)
        with patch.object(self.window,'show_plan',return_value=True),patch.object(UI,'BASE',self.root): page.apply();_isolation.drain(self.window)
        self.assertFalse(source.exists()); self.assertFalse(subtitle.exists()); self.assertEqual(page.rows,[])
        self.assertTrue(jobs[0][1].is_file());self.assertEqual(jobs[0][1].read_bytes(),b'video');self.assertEqual(jobs[1][1].read_bytes(),b'subtitle')

    def test_studio_edit_undo(self):
        source=self.root/'example.srt'; source.write_text('1\n00:00:01,000 --> 00:00:03,000\nMerhaba.\n',encoding='utf8')
        page=self.window.studio; page.load_path(source); page.text.setPlainText('Düzenlenmiş metin.'); page.commit()
        self.assertEqual(page.cues[0]['text'],'Düzenlenmiş metin.'); page.undo(); self.assertEqual(page.cues[0]['text'],'Merhaba.')
        with patch.object(self.window,'confirm',return_value=True): page.shift.setValue(-200); page.shift_time()
        self.assertEqual(page.cues[0]['start'],800)
        with patch.object(self.window,'confirm',return_value=True): page.save()
        self.assertEqual(read_srt(source)[1][0]['start'],800)

if __name__=='__main__': unittest.main(verbosity=2)
