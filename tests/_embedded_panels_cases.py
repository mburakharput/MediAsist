import os,sys,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch,Mock
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'uygulama'),str(ROOT/'tests')]
import _isolation
import ModernArayuz as U,ModernModuller as M,UygulamaAyarlari as S
from PanelWidgets import W,Dialog,InputDialog
from PySide6 import QtCore as C,QtWidgets as Qt
from KlasorSablonlari import template_controls

class EmbeddedPanels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=Qt.QApplication.instance() or Qt.QApplication([]);U.configure_app(cls.app)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.guards=[patch.object(U,'PROFILE_FILE',self.root/'profiles.json'),patch.object(S,'SETTINGS_FILE',self.root/'settings.json')]
        for g in self.guards:g.start()
        self.w=U.MainWindow();self.w.show();self.app.processEvents()
    def tearDown(self):
        self.w.studio.path=None;self.w.review.reviews=[];self.w.close();self.w.deleteLater();self.app.processEvents()
        for g in reversed(self.guards):g.stop()
        self.tmp.cleanup()
    def test_sidebar_update_at_bottom_below_settings_and_version(self):
        layout=self.w.sidebar_layout
        self.assertLess(layout.indexOf(self.w.settings_button),layout.indexOf(self.w.install_button))
        self.assertLess(layout.indexOf(self.w.install_button),layout.indexOf(self.w.version_label))
        self.assertGreater(layout.indexOf(self.w.version_label),layout.indexOf(self.w.update_button))
        self.assertEqual(layout.itemAt(layout.count()-1).widget(),self.w.version_label)
        from update_ui import display_version
        from update_config import CONFIG
        self.assertIn('>'+display_version(CONFIG['version'])+'</a>',self.w.version_label.text())
    def test_only_sidebar_update_control_and_no_redundant_footer(self):
        from update_ui import install_qt
        from update_config import CONFIG
        control,*_=install_qt(self.w,CONFIG,Mock(),auto_check=False)
        self.assertIs(control,self.w.update_button)
        self.assertEqual(self.w.menuBar().actions(),[])
        self.assertEqual([b for b in self.w.findChildren(Qt.QPushButton) if b.text()=='Güncellemeler'],[control])
        self.assertFalse(any('Tüm araçlar' in label.text() for label in self.w.findChildren(Qt.QLabel)))
    def test_real_form_is_embedded_and_cancel_restores_workspace(self):
        previous=self.w.stack.currentWidget();target=self.w.naming.profile;target.setFocus();self.app.processEvents();dialog=Dialog(self.w);dialog.setWindowTitle('Test form')
        layout=W.QVBoxLayout(dialog);layout.addWidget(W.QLineEdit('Keep'))
        state={}
        def inspect():
            state.update(is_window=dialog.isWindow(),modal=self.app.activeModalWidget(),parent=dialog.parentWidget(),nav=self.w.settings_button.isEnabled())
            dialog.reject()
        C.QTimer.singleShot(0,inspect)
        with patch.object(Qt.QDialog,'exec',side_effect=AssertionError('Native dialog forbidden')):
            result=dialog.exec()
        self.assertEqual(result,0);self.assertFalse(state['is_window']);self.assertIsNone(state['modal']);self.assertFalse(state['nav'])
        self.assertIs(self.w.stack.currentWidget(),previous);self.assertTrue(self.w.settings_button.isEnabled())
        self.assertIs(self.app.focusWidget(),target)
        self.assertEqual(self.w._inline_panels,[])
    def test_inline_question_requires_explicit_choice(self):
        evidence={}
        def click():
            box=self.w._inline_panels[-1];evidence['is_window']=box.isWindow()
            box.button(W.QMessageBox.StandardButton.Yes).click()
        C.QTimer.singleShot(0,click)
        self.assertTrue(self.w.confirm('Onay','Uygulansın mı?'))
        self.assertFalse(evidence['is_window'])
        from PySide6 import QtTest
        defaults=[]
        def press_enter():
            box=self.w._inline_panels[-1]
            defaults.append(box.defaultButton() is box.button(W.QMessageBox.StandardButton.No))
            QtTest.QTest.keyClick(box,C.Qt.Key.Key_Return)
        C.QTimer.singleShot(0,press_enter)
        self.assertFalse(self.w.confirm('Onay','Bu işlem uygulanmasın.'))
        self.assertEqual(defaults,[True])
    def test_nested_form_restores_parent_without_leaking_pages(self):
        count=self.w.stack.count();outer=Dialog(self.w);outer.setWindowTitle('Outer')
        def nested():
            inner=Dialog(outer);inner.setWindowTitle('Inner')
            C.QTimer.singleShot(0,inner.accept)
            self.assertEqual(inner.exec(),1)
            outer.reject()
        C.QTimer.singleShot(0,nested)
        self.assertEqual(outer.exec(),0);self.assertEqual(self.w.stack.count(),count)
    def test_notice_does_not_open_window_or_switch_workspace(self):
        previous=self.w.stack.currentWidget()
        W.QMessageBox.warning(self.w,'Uyarı','Dosya değiştirilmedi.')
        self.assertIs(self.w.stack.currentWidget(),previous);self.assertTrue(self.w.notice_panel.isVisible())
        self.assertIn('Dosya değiştirilmedi',self.w.notice_text.text());self.assertIsNone(self.app.activeModalWidget())
    def test_component_scan_ready_does_not_download_and_missing_requires_approval(self):
        self.w.repair_components=Mock()
        with patch.object(M,'installation_checks',return_value=[('ffmpeg','Hazır','Ses','', '')]):
            self.w.show_installation_status()
            self.wait_for_component_scan()
            controls=self.w.stack.currentWidget().findChildren(Qt.QPushButton)
            repair=next(b for b in controls if b.text()=='Eksik bileşenleri tamamla')
            repair.click();self.w.repair_components.assert_not_called()
        with patch.object(M,'installation_checks',return_value=[('ffmpeg','Paket eksik','Ses','', '')]):
            scan=next(b for b in self.w.stack.currentWidget().findChildren(Qt.QPushButton)
                      if b.text()=='Bileşenleri tara')
            scan.click();self.wait_for_component_scan()
        with patch.object(self.w,'confirm',return_value=False):
            repair.click();self.w.repair_components.assert_not_called()
        with patch.object(self.w,'confirm',return_value=True):
            repair.click();self.w.repair_components.assert_called_once()
    def test_component_scan_runs_off_the_ui_thread(self):
        release=threading.Event();observed=[];ui_thread=threading.get_ident()
        def blocked_scan():
            observed.append(threading.get_ident())
            release.wait(2)
            return []
        with patch.object(M,'installation_checks',side_effect=blocked_scan):
            self.w.show_installation_status()
            try:
                page=self.w.stack.currentWidget()
                self.w.navigate('İsimlendirme')
                self.assertIs(self.w.stack.currentWidget(),self.w.page_wrappers['İsimlendirme'])
                self.w.show_installation_status()
                self.assertIs(self.w.stack.currentWidget(),page)
                self.assertEqual(len(self.w._component_status_tasks),1)
                self.assertTrue(self.w._component_status_tasks[0].isRunning())
            finally:
                release.set();self.wait_for_component_scan()
        self.assertEqual(len(observed),1)
        self.assertNotEqual(observed[0],ui_thread)
        release=threading.Event();started=threading.Event();external_threads=[]
        def blocked_external_scan():
            external_threads.append(threading.get_ident());started.set();release.wait(2);return []
        with patch('MedyaBilesenGorunum.scan_external_components',side_effect=blocked_external_scan):
            page=self.w.stack.currentWidget()
            scan=next(b for b in page.findChildren(Qt.QPushButton)
                      if b.text()=='Sistem araçlarını denetle')
            scan.click()
            try:
                deadline=time.monotonic()+3
                while time.monotonic()<deadline and not started.is_set():
                    self.app.processEvents();time.sleep(.005)
                self.assertTrue(started.is_set())
                self.w.navigate('İsimlendirme');self.w.show_installation_status()
                self.assertIs(self.w.stack.currentWidget(),page)
                self.assertEqual(len(self.w._external_component_tasks),1)
                self.assertFalse(scan.isEnabled())
            finally:
                release.set();deadline=time.monotonic()+3
                while time.monotonic()<deadline and (
                        getattr(self.w,'_external_component_tasks',[]) or
                        getattr(self.w,'_component_status_tasks',[])):
                    self.app.processEvents();time.sleep(.005)
        self.assertEqual(len(external_threads),1)
    def wait_for_component_scan(self):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            self.app.processEvents()
            tasks=getattr(self.w,'_component_status_tasks',[])
            if tasks and all(not task.isRunning() for task in tasks):
                self.app.processEvents()
            if not tasks:return
            time.sleep(.005)
        self.fail('Component status scan did not finish')
    def test_template_choices_show_meaningful_preview_and_preserve_custom_text(self):
        host=Qt.QWidget();layout=Qt.QVBoxLayout(host);controls=template_controls(layout,{})
        self.assertEqual(controls['season_template'].text(),'{title} {season} ({season_years})')
        sample=next(x for x in host.findChildren(Qt.QLabel) if 'Örnek klasör ağacı' in x.text())
        self.assertIn('2018–2019',sample.text());self.assertIn('2018–2023',sample.text())
        season=host.findChildren(Qt.QComboBox)[1];season.setCurrentIndex(1)
        self.assertEqual(controls['season_template'].text(),'Sezon {season_number}')
        self.assertIn('Sezon 01',sample.text())
        advanced=host.findChild(Qt.QCheckBox);self.assertFalse(advanced.isChecked())
        custom=Qt.QWidget();parts=template_controls(Qt.QVBoxLayout(custom),{'root_template':'Arşiv - {title}'})
        self.assertEqual(parts['root_template'].text(),'Arşiv - {title}');self.assertTrue(custom.findChild(Qt.QCheckBox).isChecked())
