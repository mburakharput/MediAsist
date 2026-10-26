import importlib.util,unittest,sys,os,time,queue,tempfile,hashlib,base64
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
os.environ['QT_QPA_PLATFORM']='offscreen'
ROOT=Path(__file__).resolve().parents[1]
PREFIX='uygulama'
sys.path.insert(0,str(ROOT/PREFIX))
def module(name):
    spec=importlib.util.spec_from_file_location('notify_'+name,ROOT/PREFIX/(name+'.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
ui=module('update_ui');u=module('release_updater')
ITEM=dict(version='9.0.0',name='App-9.0.0-Setup-x64.exe',size=2,sha256=hashlib.sha256(b'MZ').hexdigest())
CONFIG=dict(version='1.0.0',asset_prefix='App',publisher_thumbprints=['ABC'])
class InstallHandoff(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.exe=self.root/'App.exe';self.exe.write_bytes(b'existing');(self.root/'unins000.exe').write_bytes(b'uninstaller')
        self.setup=self.root/ITEM['name'];self.setup.write_bytes(b'MZ')
    def prepare(self):
        with patch.object(sys,'frozen',True,create=True),patch.object(sys,'executable',str(self.exe)),patch.object(u,'authenticate') as verify:
            result=u.installation_command(self.setup,CONFIG,ITEM);verify.assert_called_once();return result
    def test_waits_for_exit_revalidates_silent_installs_and_reopens(self):
        with patch.object(u.subprocess,'Popen') as launch:command=self.prepare()
        launch.assert_not_called();script=base64.b64decode(command[-1]).decode('utf-16-le')
        for expected in ['Wait-Process','FileShare','-Verb RunAs','/VERYSILENT','/NORESTART','/NOCLOSEAPPLICATIONS',str(self.exe.resolve())]:self.assertIn(expected,script)
        self.assertNotIn('Stop-Process',script);self.assertNotIn('taskkill',script)
        self.assertLess(script.index('Wait-Process'),script.index('$setup=Start-Process'))
    def test_paths_with_spaces_and_apostrophes_remain_data(self):
        folder=self.root/"Türkçe boşluk O'Neill";folder.mkdir()
        self.exe=folder/'App.exe';self.exe.write_bytes(b'existing');(folder/'unins000.exe').write_bytes(b'uninstaller')
        self.setup=folder/ITEM['name'];self.setup.write_bytes(b'MZ')
        script=base64.b64decode(self.prepare()[-1]).decode('utf-16-le')
        self.assertIn(str(self.exe.resolve()).replace("'","''"),script)
        self.assertIn('/DIR=',script)
    def test_modified_installer_never_prepared(self):
        self.setup.write_bytes(b'XX')
        with self.assertRaises(u.UpdateError):self.prepare()
    def test_portable_installation_is_not_silently_converted(self):
        (self.root/'unins000.exe').unlink()
        with self.assertRaises(u.UpdateError):self.prepare()
    def test_repair_allows_only_signed_current_or_newer_installer(self):
        equal=dict(ITEM,version=CONFIG['version'],name='App-'+CONFIG['version']+'-Setup-x64.exe')
        path=self.root/equal['name'];path.write_bytes(b'MZ')
        with patch.object(sys,'frozen',True,create=True),patch.object(sys,'executable',str(self.exe)),patch.object(u,'authenticate') as verify:
            with self.assertRaises(u.UpdateError):u.installation_command(path,CONFIG,equal)
            u.installation_command(path,CONFIG,equal,repair=True);verify.assert_called_once()
        with patch.object(u,'check',return_value=dict(ITEM,version='0.1.0')),patch.object(u,'download') as download:
            with self.assertRaises(u.UpdateError):u.download_for_repair(CONFIG)
            download.assert_not_called()
    def test_repair_download_is_verified_before_handoff(self):
        with patch.object(u,'check',return_value=ITEM),patch.object(u,'download',return_value=self.setup) as download,patch.object(u,'installation_command',return_value=['repair-helper']) as prepare:
            self.assertEqual(u.download_for_repair(CONFIG),['repair-helper'])
            download.assert_called_once_with(CONFIG,ITEM);prepare.assert_called_once_with(self.setup,CONFIG,ITEM,repair=True)
    def test_launcher_is_hidden_and_nonblocking(self):
        with patch.object(u.subprocess,'Popen') as launch:u.launch_prepared(['trusted-helper'])
        self.assertTrue(launch.call_args.kwargs['creationflags'] & 0x08000000)

if hasattr(ui,'install_tk'):
    import tkinter as tk
    from tkinter import messagebox
    class MenuNotification(unittest.TestCase):
        def setUp(self):
            self.root=tk.Tk();self.root.withdraw();self.fake=SimpleNamespace(check=Mock(return_value=ITEM),download_for_install=Mock(return_value=['helper']),launch_prepared=Mock())
            self.info=patch.object(messagebox,'showinfo').start();self.error=patch.object(messagebox,'showerror').start();self.warning=patch.object(messagebox,'showwarning').start();self.ask=patch.object(messagebox,'askyesno',return_value=False).start();self.addCleanup(patch.stopall)
        def tearDown(self):
            try:self.root.destroy()
            except tk.TclError:pass
        def pump(self,predicate):
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                try:self.root.update()
                except tk.TclError:pass
                if predicate():return
                time.sleep(.01)
            self.fail('Update callback did not complete')
        def menu(self):
            bar=self.root.nametowidget(self.root.cget('menu'));return self.root.nametowidget(bar.entrycget('end','menu'))
        def install(self,close=None):return ui.install_tk(self.root,CONFIG,self.fake,close_for_update=close,auto_delay_ms=1)
        def test_startup_notification_and_main_menu(self):
            self.install();self.pump(lambda:self.info.called)
            self.assertEqual(self.menu().entrycget(0,'label'),'Güncellemeleri kontrol et');self.assertIn('9.0.0',self.menu().entrycget(1,'label'));self.fake.download_for_install.assert_not_called()
        def test_offline_background_check_stays_quiet(self):
            self.fake.check.side_effect=OSError('offline');button=self.install();self.pump(lambda:self.fake.check.called and str(button['state'])=='normal')
            self.info.assert_not_called();self.error.assert_not_called();self.warning.assert_not_called()
        def test_no_new_version_does_not_interrupt_startup(self):
            self.fake.check.return_value=None;button=self.install();self.pump(lambda:self.fake.check.called and str(button['state'])=='normal');self.info.assert_not_called()
        def test_cancelled_close_never_starts_installation_even_on_later_close(self):
            close=Mock(return_value=False);self.install(close);self.pump(lambda:self.info.called);self.ask.return_value=True;self.menu().invoke(1);self.pump(lambda:close.called);self.root.destroy();self.fake.launch_prepared.assert_not_called()
        def test_manual_check_only_informs_without_installing(self):
            ui.install_qt(self.window,CONFIG,self.fake,auto_check=False)
            self.menu().actions()[0].trigger();self.pump(lambda:self.info.called)
            self.fake.download_for_install.assert_not_called();self.fake.launch_prepared.assert_not_called()
        def test_successful_close_hands_off_once(self):
            def close():self.root.destroy();return True
            self.install(close);self.pump(lambda:self.info.called);self.ask.return_value=True;self.menu().invoke(1);self.pump(lambda:self.fake.launch_prepared.called);self.fake.launch_prepared.assert_called_once_with(['helper']);self.ask.assert_not_called()
else:
    from PySide6 import QtWidgets as W
    class MenuNotification(unittest.TestCase):
        @classmethod
        def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([]);cls.app.setQuitOnLastWindowClosed(False)
        def setUp(self):
            class Window(W.QMainWindow):
                allow=False;attempts=0
                def closeEvent(self,event):
                    self.attempts+=1
                    event.accept() if self.allow else event.ignore()
            self.window=Window();self.window.show();self.fake=SimpleNamespace(check=Mock(return_value=ITEM),download_for_install=Mock(return_value=['helper']),launch_prepared=Mock())
            self.info=patch.object(W.QMessageBox,'information').start();self.warning=patch.object(W.QMessageBox,'warning').start();self.ask=patch.object(W.QMessageBox,'question',return_value=W.QMessageBox.StandardButton.No).start();self.addCleanup(patch.stopall)
        def tearDown(self):self.window.allow=True;self.window.close();self.window.deleteLater();self.app.processEvents()
        def pump(self,predicate):
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                self.app.processEvents()
                if predicate():return
                time.sleep(.01)
            self.fail('Update callback did not complete')
        def install(self):
            result=ui.install_qt(self.window,CONFIG,self.fake,auto_delay_ms=1);self.update_button=result[0];return result
        def button(self):return self.update_button
        def test_startup_notification_and_main_menu(self):
            self.install();self.pump(lambda:'Güncelle · ' in self.button().text());self.assertEqual(self.window.menuBar().actions(),[]);self.assertIn('9.0.0',self.button().text());self.info.assert_not_called();self.fake.download_for_install.assert_not_called()
        def test_offline_background_check_stays_quiet(self):
            self.fake.check.side_effect=OSError('offline');button,*_=self.install();self.pump(lambda:self.fake.check.called and button.isEnabled());self.info.assert_not_called();self.warning.assert_not_called()
        def test_no_new_version_does_not_interrupt_startup(self):
            self.fake.check.return_value=None;button,*_=self.install();self.pump(lambda:self.fake.check.called and button.isEnabled());self.info.assert_not_called()
        def test_cancelled_close_never_starts_installation_even_on_later_close(self):
            self.install();self.pump(lambda:'Güncelle · ' in self.button().text());self.ask.return_value=W.QMessageBox.StandardButton.Yes;self.button().click();self.pump(lambda:self.window.attempts>0);self.window.allow=True;self.window.close();self.fake.launch_prepared.assert_not_called()
        def test_running_work_is_not_cancelled_for_an_update(self):
            self.window._task=object();self.install();self.pump(lambda:'Güncelle · ' in self.button().text())
            self.ask.return_value=W.QMessageBox.StandardButton.Yes;self.button().click();self.app.processEvents()
            self.assertEqual(self.window.attempts,0);self.fake.download_for_install.assert_not_called();self.fake.launch_prepared.assert_not_called()
        def test_manual_check_only_informs_without_installing(self):
            self.update_button=ui.install_qt(self.window,CONFIG,self.fake,auto_check=False)[0]
            self.button().click();self.pump(lambda:'Güncelle · ' in self.button().text())
            self.fake.download_for_install.assert_not_called();self.fake.launch_prepared.assert_not_called()
        def test_successful_close_hands_off_once(self):
            self.window.allow=True;self.install();self.pump(lambda:'Güncelle · ' in self.button().text());self.ask.return_value=W.QMessageBox.StandardButton.Yes;self.button().click();self.pump(lambda:self.fake.launch_prepared.called);self.fake.launch_prepared.assert_called_once_with(['helper']);self.ask.assert_not_called()

class VersionDisplayTests(unittest.TestCase):
    def test_short_label_preserves_other_version_formats(self):
        self.assertEqual(ui.display_version("2026.10.25.1"),"10.25.1")
        self.assertEqual(ui.display_version("1.2.3"),"1.2.3")
        self.assertEqual(ui.display_version("bad.version"),"bad.version")
