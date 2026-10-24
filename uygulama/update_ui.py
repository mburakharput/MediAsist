"""Small UI adapters; network and hashing run outside the UI thread."""
import queue,threading

def install_qt(window,config,updater):
    from PySide6 import QtCore as C,QtWidgets as W
    events=queue.Queue()
    button=W.QPushButton('Güncellemeleri denetle',window)
    window.statusBar().addPermanentWidget(button)
    timer=C.QTimer(window);timer.setInterval(100)
    state={'kind':'check'}
    def worker(fn):
        try:events.put((True,fn()))
        except Exception as exc:events.put((False,str(exc)))
    def start(fn,kind):
        state['kind']=kind;button.setEnabled(False);threading.Thread(target=worker,args=(fn,),daemon=True).start();timer.start()
    def poll():
        try:ok,value=events.get_nowait()
        except queue.Empty:return
        timer.stop();button.setEnabled(True)
        if not ok:W.QMessageBox.warning(window,'Güncelleme',value);return
        if state['kind']=='check':
            if value is None:W.QMessageBox.information(window,'Güncelleme','Daha yeni yayımlanmış sürüm bulunamadı.');return
            if W.QMessageBox.question(window,'Yeni sürüm',value['version']+' sürümü bulundu. Doğrulanmış kurulumu indirmek ister misin?')==W.QMessageBox.StandardButton.Yes:
                start(lambda:updater.download(config,value),'download')
        elif W.QMessageBox.question(window,'Kurulum hazır','Çalışmanı kaydet ve uygulamayı kapat. Kurulum sihirbazı açılsın mı?')==W.QMessageBox.StandardButton.Yes:
            updater.launch(value)
    timer.timeout.connect(poll);button.clicked.connect(lambda:start(lambda:updater.check(config),'check'))
    return button,timer
