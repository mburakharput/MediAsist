"""Signed UI fixture, used only by the disposable Windows acceptance runner.

This file is never bundled into or imported by the production application. The
runner signs it with an in-memory, ephemeral key compiled into its TEST ONLY EXE.
"""
import io
import json
import os
from pathlib import Path
import sys
import time

from PySide6 import QtCore as C, QtWidgets as W
from patch_runtime import Store, root_for
from update_config import CONFIG
import release_updater
from update_ui import install_qt


def main():
    fixture = json.loads(Path(os.environ['MEDIASIST_ACCEPTANCE_INPUT']).read_text('utf-8'))
    report = Path(os.environ['MEDIASIST_ACCEPTANCE_REPORT'])
    store = Store(root_for(CONFIG), CONFIG)
    app = W.QApplication.instance() or W.QApplication(sys.argv)
    started = time.monotonic()
    notices = []
    requests = []
    state = {'phase': 'health', 'cancelled': False}

    def emit(status, **extra):
        data = dict(status=status, pid=os.getpid(), frozen=bool(getattr(sys, 'frozen', False)),
                    version=CONFIG['version'], base_version=CONFIG.get('base_version'),
                    pending=store.read()['pending'], notices=notices, requests=requests, **extra)
        temp = report.with_suffix('.partial')
        temp.write_text(json.dumps(data), encoding='utf-8')
        os.replace(temp, report)

    def finish(status, **extra):
        emit(status, **extra)
        app.exit(0)

    # Only the network boundary is substituted. Candidate selection, signature
    # validation, bounded download, close handling, activation and restart are real.
    def offline_url(url):
        requests.append(url)
        if url.startswith('https://api.github.com/repos/'+CONFIG['repository']+'/releases?'):
            return io.BytesIO(json.dumps([fixture['release']]).encode('ascii'))
        path = fixture.get('responses', {}).get(url)
        if path is None:
            raise RuntimeError('Unexpected network request in isolated fixture')
        return io.BytesIO(Path(path).read_bytes())
    release_updater.open_url = offline_url

    class Window(W.QMainWindow):
        def closeEvent(self, event):
            if fixture['mode'] == 'cancel':
                state['cancelled'] = True
                event.ignore()
            else:
                event.accept()

        def show_notice(self, title, text, level):
            notices.append(dict(title=title, text=text, level=level))

    window = Window()
    window.update_button = W.QPushButton('Updates', window)
    window.setCentralWidget(window.update_button)
    if fixture['mode'] == 'hold':
        import patch_runtime
        patch_runtime.mark_healthy = lambda: None
    window._updater = install_qt(window, CONFIG, release_updater, auto_check=False)
    window.show()
    emit('started')

    def tick():
        try:
            if time.monotonic()-started > 90:
                finish('failed', reason='UI scenario timed out')
                return
            if fixture['mode'] == 'hold':
                return
            if store.read()['pending']:
                return
            if fixture['mode'] == 'observe' or CONFIG['version'] == fixture.get('target_version'):
                finish('passed')
                return
            if any(n['level'] == 'warning' for n in notices):
                finish('failed', reason='Updater displayed a warning')
                return
            if state['phase'] == 'health':
                state['phase'] = 'check'
                window.update_button.click()
            elif state['phase'] == 'check' and window.update_button.isEnabled() and any(n['title'] == 'Güncelleme mevcut' for n in notices):
                state['phase'] = 'install'
                window.update_button.click()
            elif fixture['mode'] == 'cancel' and state['cancelled']:
                finish('passed', cancelled_close=True)
        except Exception as exc:
            finish('failed', reason=repr(exc))
    timer = C.QTimer(window)
    timer.setInterval(100)
    timer.timeout.connect(tick)
    timer.start()
    return app.exec()
