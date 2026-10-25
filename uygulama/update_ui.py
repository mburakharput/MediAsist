"""Main-menu update checks, quiet startup checks and safe install handoff."""
import queue,threading

def display_version(value):
    """Short label only; signed versions and update ordering stay unchanged."""
    parts=str(value).split(".")
    return ".".join(parts[1:]) if len(parts)==4 and len(parts[0])==4 and all(p.isdigit() for p in parts) else str(value)

def install_qt(window,config,updater,auto_check=True,auto_delay_ms=5000):
    from PySide6 import QtCore as C,QtWidgets as W
    events=queue.Queue();state=dict(busy=False,alive=True,item=None,announced=set())
    button=W.QPushButton('Güncellemeleri kontrol et',window);window.statusBar().addPermanentWidget(button)
    menu=window.menuBar().addMenu('Güncellemeler')
    check_action=menu.addAction('Güncellemeleri kontrol et');install_action=menu.addAction('Güncelleştir');install_action.setEnabled(False)
    current_action=menu.addAction('MediAsist '+display_version(config['version']));current_action.setEnabled(False)
    timer=C.QTimer(window);timer.setInterval(80)
    auto_timer=C.QTimer(window);auto_timer.setInterval(6*60*60*1000)
    startup=C.QTimer(window);startup.setSingleShot(True)
    def refresh():
        item=state['item'];button.setEnabled(not state['busy']);check_action.setEnabled(not state['busy']);install_action.setEnabled(bool(item) and not state['busy'])
        label=('İndiriliyor ve doğrulanıyor...' if state.get('kind')=='install' else 'Kontrol ediliyor...') if state['busy'] else 'Güncelleştir · '+display_version(item['version']) if item else 'Güncellemeleri kontrol et'
        button.setText(label);install_action.setText('Güncelleştir · '+display_version(item['version']) if item else 'Güncelleştir');menu.setTitle('Güncellemeler · Yeni sürüm' if item else 'Güncellemeler')
    def start(fn,kind,background=False):
        if state['busy'] or not state['alive']:return
        state.update(busy=True,kind=kind,background=background);refresh()
        def worker():
            try:events.put((True,fn()))
            except Exception as exc:events.put((False,str(exc)))
        threading.Thread(target=worker,daemon=True).start();timer.start()
    def active_work():
        if any(window.__dict__.get(key) is not None for key in ('_task','thread','active_worker')):return True
        if any(getattr(getattr(window,name,None),'worker',None) is not None for name in ('sorting_page','content_page','workflow_controls')):return True
        return bool(getattr(getattr(window,'photo_viewer',None),'workers',None))
    def defer():window.statusBar().showMessage('Güncelleme ertelendi. Devam eden işlemin tamamlanmasını bekleyip çalışmanı kaydettikten sonra tekrar dene.',8000)
    def offer(item):
        if not item or state['busy']:return
        if active_work():defer();return
        start(lambda:updater.download_for_install(config,item),'install')
    def poll():
        try:ok,value=events.get_nowait()
        except queue.Empty:return
        timer.stop();state['busy']=False;refresh()
        if not ok:
            if not state['background']:W.QMessageBox.warning(window,'Güncelleme',value)
            return
        if state['kind']=='install':
            if active_work():defer();return
            if window.close():
                state['alive']=False;auto_timer.stop();startup.stop()
                try:updater.launch_prepared(value)
                except Exception:W.QMessageBox.warning(None,'Güncelleme','Güncelleme başlatılamadı. Uygulamayı yeniden açıp tekrar deneyin.')
            else:defer()
            return
        state['item']=value;refresh()
        if value:
            if not state['background'] or value['version'] not in state['announced']:
                state['announced'].add(value['version']);W.QMessageBox.information(window,'Güncelleme mevcut',display_version(value['version'])+' sürümü hazır. Ana menüde Güncellemeler → Güncelleştir seçeneğini kullanabilirsin.')
        elif not state['background']:W.QMessageBox.information(window,'Güncelleme','Daha yeni yayımlanmış sürüm bulunamadı.')
    def check(background=False):start(lambda:updater.check(config),'check',background)
    timer.timeout.connect(poll);button.clicked.connect(lambda:offer(state['item']) if state['item'] else check(False));check_action.triggered.connect(lambda:check(False));install_action.triggered.connect(lambda:offer(state['item']))
    startup.timeout.connect(lambda:check(True));auto_timer.timeout.connect(lambda:check(True))
    if auto_check:startup.start(auto_delay_ms);auto_timer.start()
    return button,timer,startup,auto_timer

