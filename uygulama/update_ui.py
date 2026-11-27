"""One sidebar update control, quiet startup checks and safe install handoff."""
import queue,threading

def display_version(value):
    """Short label only; signed versions and update ordering stay unchanged."""
    parts=str(value).split(".")
    return ".".join(parts[1:]) if len(parts)==4 and len(parts[0])==4 and all(p.isdigit() for p in parts) else str(value)

def install_qt(window,config,updater,auto_check=True,auto_delay_ms=5000):
    from PySide6 import QtCore as C,QtWidgets as W
    from patch_runtime import mark_healthy
    C.QTimer.singleShot(5000, mark_healthy)
    events=queue.Queue();state=dict(busy=False,alive=True,item=None,announced=set(),progress=None,checked=False)
    button=getattr(window,'update_button',None)
    if button is None:
        button=W.QPushButton('Güncellemeleri kontrol et',window);window.statusBar().addPermanentWidget(button)
    def notify(title,text,warning=False):
        if hasattr(window,'show_notice'):window.show_notice(title,text,'warning' if warning else 'info')
        elif warning:W.QMessageBox.warning(window,title,text)
        else:W.QMessageBox.information(window,title,text)
    timer=C.QTimer(window);timer.setInterval(80)
    auto_timer=C.QTimer(window);auto_timer.setInterval(6*60*60*1000)
    startup=C.QTimer(window);startup.setSingleShot(True)
    def refresh():
        item=state['item']
        button.setEnabled(not state['busy'])
        if state['busy']:
            if state.get('kind') in ('install','repair'):
                progress=state.get('progress')
                if progress:
                    done,total=progress
                    pct=round(100*done/total) if total else 0
                    label=f'İndiriliyor %{pct}'
                else:
                    label='İndirme hazırlanıyor…'
            else:
                label='Kontrol ediliyor…'
        elif item:
            label='Güncelle · '+display_version(item['version'])
        elif state['checked']:
            label='Güncelsin'
        else:
            label='Güncellemeler'
        # Fit the progress caption to the actual sidebar button, including DPI scaling.
        # Details are retained in the tooltip rather than squeezed into the caption.
        if state['busy'] and state.get('kind') in ('install','repair') and state.get('progress'):
            pct=round(100*state['progress'][0]/state['progress'][1]) if state['progress'][1] else 0
            available=max(0,button.width()-24)
            if available and button.fontMetrics().horizontalAdvance(label)>available:
                label=f'İndir %{pct}'
            if available and button.fontMetrics().horizontalAdvance(label)>available:
                label=f'%{pct}'
        button.setText(label)
        if state['busy'] and state.get('kind') in ('install','repair') and state.get('progress'):
            done,total=state['progress']
            button.setToolTip(f'{done // (1024*1024)} / {max(1,(total + 1024*1024 - 1) // (1024*1024))} MB indirildi')
        else:
            button.setToolTip(label)
        # Use both color and a version label; this stays legible in light/dark themes.
        if item and not state['busy']:
            button.setStyleSheet('QPushButton { background-color: #b6f5ee; color: #07534f; border: 2px solid #14a7a0; border-radius: 8px; font-weight: 700; padding: 7px 10px; } QPushButton:hover { background-color: #92ebe1; }')
        else:
            button.setStyleSheet('')
    def start(fn,kind,background=False):
        if state['busy'] or not state['alive']:return
        state.update(busy=True,kind=kind,background=background,progress=None);refresh()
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
        start(lambda:updater.download_for_install(config,item,progress=lambda done,total:events.put(('progress',(done,total)))),'install')
    def poll():
        try:ok,value=events.get_nowait()
        except queue.Empty:return
        if ok=='progress':
            state['progress']=value
            while True:
                try:next_ok,next_value=events.get_nowait()
                except queue.Empty:break
                if next_ok=='progress':
                    state['progress']=next_value
                else:
                    events.put((next_ok,next_value))
                    break
            refresh()
            return
        timer.stop();state['busy']=False;state['progress']=None;refresh()
        if not ok:
            if not state['background']:notify('Güncelleme',value,True)
            return
        if state['kind'] in ('install','repair'):
            if active_work():defer();return
            if window.close():
                state['alive']=False;auto_timer.stop();startup.stop()
                try:updater.launch_prepared(value)
                except Exception:notify('Güncelleme','Güncelleme başlatılamadı. Uygulamayı yeniden açıp tekrar deneyin.',True)
            else:defer()
            return
        state['item']=value;state['checked']=True;refresh()
        # New-version status stays inside the sidebar control.
    def repair_components():
        if state['busy'] or not state['alive']:return
        if active_work():defer();return
        start(lambda:updater.download_for_repair(config,progress=lambda done,total:events.put(('progress',(done,total)))),'repair')
    window.repair_components=repair_components
    def check(background=False):start(lambda:updater.check(config),'check',background)
    timer.timeout.connect(poll);button.clicked.connect(lambda:offer(state['item']) if state['item'] else check(False))
    startup.timeout.connect(lambda:check(True));auto_timer.timeout.connect(lambda:check(True))
    if auto_check:startup.start(auto_delay_ms);auto_timer.start()
    return button,timer,startup,auto_timer


