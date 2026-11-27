"""Reference composition using existing editor and player objects."""
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from ReferansSimgeleri import icon


class EditorHistoryKeys(C.QObject):
    def __init__(self,page):
        super().__init__(page);self.page=page;self.shortcuts=[]
        for field in (page.text,page.start,page.end):field.installEventFilter(self)
        for key,redo in [('Ctrl+Z',False),('Ctrl+Y',True),('Ctrl+Shift+Z',True)]:
            shortcut=G.QShortcut(G.QKeySequence(key),page);shortcut.setContext(C.Qt.ShortcutContext.WidgetWithChildrenShortcut);shortcut.activated.connect(lambda redo=redo:self.apply(redo));self.shortcuts.append(shortcut)
    def apply(self,redo=False):
        page=self.page;focus=W.QApplication.focusWidget()
        if focus is page.text:
            available=focus.document().isRedoAvailable() if redo else focus.document().isUndoAvailable()
            if available:
                (focus.redo if redo else focus.undo)();return
        if focus in (page.start,page.end):
            available=focus.isRedoAvailable() if redo else focus.isUndoAvailable()
            if available:
                (focus.redo if redo else focus.undo)();return
        (page.redo if redo else page.undo)()
    def eventFilter(self,watched,event):
        if event.type() in (C.QEvent.Type.ShortcutOverride,C.QEvent.Type.KeyPress):
            redo=event.matches(G.QKeySequence.StandardKey.Redo) or (event.key()==C.Qt.Key.Key_Z and bool(event.modifiers()&C.Qt.KeyboardModifier.ControlModifier) and bool(event.modifiers()&C.Qt.KeyboardModifier.ShiftModifier))
            undo=event.matches(G.QKeySequence.StandardKey.Undo)
            if redo or undo:
                event.accept()
                if event.type()==C.QEvent.Type.KeyPress:self.apply(bool(redo))
                return True
        return False


class ViewportFit(C.QObject):
    def __init__(self,window):
        super().__init__(window);self.window=window;self.timer=C.QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(lambda:adapt_window(window));self.watched=set()
    def eventFilter(self,watched,event):
        if event.type()==C.QEvent.Type.Resize:self.timer.start(0)
        return False


class FileGrid(W.QGridLayout):
    def insertWidget(self,index,widget):self.parentWidget().insertWidget(index,widget)


class IconTheme(C.QObject):
    def __init__(self,window):
        super().__init__(window);self.window=window;self.timer=C.QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.refresh);window.installEventFilter(self)
    def eventFilter(self,watched,event):
        if event.type() in (C.QEvent.Type.PaletteChange,C.QEvent.Type.StyleChange):self.timer.start(0)
        return False
    def refresh(self):
        window=self.window
        adapt_window(window)
        for control,name in zip(window.nav.values(),('archive','naming','studio','mkv','operation','recovery')):control.setIcon(icon(name,'white' if control.isChecked() else None))
        for control,name in [(window.settings_button,'settings'),(window.install_button,'components'),(window.update_button,'update')]:control.setIcon(icon(name))
        for page in window.studio_workspace.editors:
            for control,name in [(page.add_subtitle_button,'add'),(page.remove_input_button,'close'),(page.preview_icon_button,'video'),(page.encoding_button,'studio')]:control.setIcon(icon(name))
            for control in page.row_editor.buttons.parentWidget().findChildren(W.QPushButton):
                name={'Satırı güncelle':'check','Geri al':'undo','Yinele':'redo','Dosyayı kaydet':'save'}.get(control.text())
                if name:control.setIcon(icon(name,'white' if control.objectName()=='primary' else None))


class FileBar(W.QFrame):
    def __init__(self,page,controls):
        super().__init__();self.page=page;self.setObjectName('referenceFileBar');self.controls=list(controls);self._signature=None
        self.setSizePolicy(W.QSizePolicy.Policy.Ignored,W.QSizePolicy.Policy.Preferred)
        self.grid=FileGrid(self);self.grid.setContentsMargins(10,8,10,8);self.grid.setSpacing(8)
        self.reflow()
    def insertWidget(self,index,widget):
        if widget in self.controls:self.controls.remove(widget)
        self.controls.insert(max(0,min(index,len(self.controls))),widget);self.reflow()
    def reflow(self,width=None):
        # Rebuild the action grid only when the usable width changes tier.
        # The old fixed single row clipped controls in dual subtitle mode.
        available=width if width is not None else self.width()
        columns=2 if available<600 else (3 if available<720 else (5 if available<1040 else len(self.controls)))
        signature=(tuple(id(widget) for widget in self.controls),columns)
        if signature==self._signature:return
        self._signature=signature
        while self.grid.count():self.grid.takeAt(0)
        for column in range(12):self.grid.setColumnStretch(column,0)
        for index,widget in enumerate(self.controls):
            self.grid.addWidget(widget,index//columns,index%columns)
        for column in range(columns):self.grid.setColumnStretch(column,1 if column==1 else 0)
    def resizeEvent(self,event):
        workspace=getattr(self.page,'column_workspace',None)
        if workspace is not None:
            scroll=workspace.primary_scroll if self.page is workspace.primary else getattr(workspace,'secondary_scroll',None)
            self.reflow(scroll.viewport().width() if scroll is not None else 480)
        else:self.reflow()
        super().resizeEvent(event)


class RowEditor(W.QFrame):
    def __init__(self,page,heading,time_host,format_layout,actions,insert_controls):
        super().__init__();self.setObjectName('referenceEditor');self.page=page
        self.setSizePolicy(W.QSizePolicy.Policy.Preferred,W.QSizePolicy.Policy.Fixed)
        self.grid=W.QGridLayout(self);self.grid.setContentsMargins(12,8,12,8);self.grid.setSpacing(6)
        self.grid.addWidget(heading,0,0,1,3)
        self.labels=[W.QLabel(text) for text in ('Başlangıç','Bitiş','Metin')]
        self.fields=[page.start,page.end,page.text]
        page.text.setFixedHeight(58)
        for field in (page.start,page.end):field.setMinimumWidth(120);field.setFixedHeight(42)
        time_host.hide();page.cps.setParent(self);page.cps.hide()
        self.footer=W.QBoxLayout(W.QBoxLayout.Direction.LeftToRight);self.footer.setSpacing(16)
        for i in range(format_layout.count()):
            widget=format_layout.itemAt(i).widget()
            if isinstance(widget,W.QLabel):widget.hide()
        format_grid=W.QGridLayout();format_grid.setHorizontalSpacing(12)
        format_grid.addWidget(page.format_action,0,0);format_grid.addWidget(page.format_scope,0,1)
        page.format_scope.setAccessibleName('Metin işleminin kapsamı')
        page.format_scope.setToolTip('İşlemin seçili metne, seçili tablo satırlarına veya satırın tamamına uygulanacağını seçin.')
        page.format_action.setMaximumWidth(260);page.format_scope.setMaximumWidth(200)
        for column,control in enumerate(insert_controls,2):format_grid.addWidget(control,0,column)
        from AltyaziCeviriBaglantisi import install as install_translation
        install_translation(page,format_grid,2+len(insert_controls))
        from Faz6OneriPaneli import translate_local
        page.local_translation_button=W.QToolButton();page.local_translation_button.setText('Yerel öneri')
        page.local_translation_button.setToolTip('İsteğe bağlı yerel sohbet API ile seçili metne çeviri önerisi; otomatik kayıt yok')
        page.local_translation_button.clicked.connect(lambda:translate_local(page))
        format_grid.addWidget(page.local_translation_button,0,3+len(insert_controls))
        format_grid.setColumnStretch(0,2);format_grid.setColumnStretch(1,1)
        format_layout.setParent(None);self.footer.addLayout(format_grid,1)
        self.buttons=W.QHBoxLayout();self.buttons.setSpacing(8)
        for control in actions.controls:
            actions.removeWidget(control);self.buttons.addWidget(control)
            if control is page.save_button:control.setObjectName('')
        self.footer.addLayout(self.buttons)
        self.footer.setAlignment(self.buttons,C.Qt.AlignmentFlag.AlignBottom)
        self.grid.addLayout(self.footer,3,0,1,3);self._wide=None;self.reflow()
    def reflow(self,width=None):
        if self._wide:return
        self._wide=True
        for w in self.labels+self.fields:self.grid.removeWidget(w)
        self.grid.removeItem(self.footer)
        for i in range(3):self.grid.setColumnStretch(i,0)
        for i,(label,field) in enumerate(zip(self.labels,self.fields)):
            self.grid.addWidget(label,1,i);self.grid.addWidget(field,2,i)
        self.grid.setColumnStretch(0,1);self.grid.setColumnStretch(1,1);self.grid.setColumnStretch(2,3)
        self.grid.addLayout(self.footer,3,0,1,3)

        self.footer.setDirection(W.QBoxLayout.Direction.LeftToRight)
    def minimumSizeHint(self):
        return super().minimumSizeHint()


def arrange_editor(page,heading,time_host):
    from ModernArayuz import ActionGrid
    layout=page.editor_layout
    layout.removeWidget(heading);layout.removeWidget(time_host);layout.removeWidget(page.text)
    formatting=next(layout.itemAt(i).layout() for i in range(layout.count()) if layout.itemAt(i).layout() and layout.itemAt(i).layout().indexOf(page.format_action)>=0)
    actions=next(layout.itemAt(i).layout() for i in range(layout.count()) if isinstance(layout.itemAt(i).layout(),ActionGrid))
    layout.removeItem(formatting);layout.removeItem(actions)
    heading.setText('Seçili satır · —')
    def update_heading(*_):heading.setText('Seçili satır · '+str(page.active_row+1) if page.active_row>=0 else 'Seçili satır · —')
    page.lines.currentCellChanged.connect(update_heading)
    page.text.textChanged.connect(update_heading)
    inserts=[]
    for i in range(page.secondary_tools.count()-1,-1,-1):
        child=page.secondary_tools.itemAt(i).layout()
        if child and child.count() and child.itemAt(0).widget() and isinstance(child.itemAt(0).widget(),W.QPushButton) and child.itemAt(0).widget().text().startswith('↑ Önüne'):
            page.secondary_tools.removeItem(child)
            while child.count():
                widget=child.takeAt(0).widget()
                if isinstance(widget,W.QPushButton):inserts.append(widget)
                elif widget:widget.hide()
            child.setParent(None);child.deleteLater()
    page.keyboard_history=EditorHistoryKeys(page)
    page.insert_row_buttons=inserts
    page.row_editor=RowEditor(page,heading,time_host,formatting,actions,inserts);layout.insertWidget(1,page.row_editor)
    page.input_list.setMaximumWidth(320)
    for control in page.input_toolbar.parentWidget().findChildren(W.QLabel):
        if page.input_toolbar.indexOf(control)>=0 and control.text()=='Altyazılar':control.hide()
    page.input_toolbar.removeWidget(page.stats);page.secondary_tools.addWidget(page.stats)
    # A compact video action retains access even when the preview is collapsed.
    page.input_toolbar.removeWidget(page.video_panel.open_button);page.video_panel.open_button.hide()
    video=W.QToolButton();video.setIcon(icon('video'));video.setText('Video önizleme');video.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    video.setToolTip('Eş videoyu seçip açın; video dosyasını sürükleyerek de önizleyebilirsiniz.')
    video.setAccessibleName('Video önizleme');video.clicked.connect(page.video_panel.open_related_video)
    page.input_toolbar.insertWidget(1,video);page.preview_icon_button=video
    remove_video=W.QToolButton()
    remove_video.setText('Videoyu kaldır')
    remove_video.setToolTip('Önizlemedeki videoyu kaldırır; video dosyasını diskten silmez.')
    remove_video.setAccessibleName('Videoyu kaldır')
    remove_video.clicked.connect(page.video_panel.remove_video)
    page.input_toolbar.insertWidget(page.input_toolbar.indexOf(page.remove_input_button)+1,remove_video)
    page.remove_video_button=remove_video
    page.remove_video_button.setEnabled(bool(page.video_panel.path))
    page.input_toolbar.removeWidget(page.encoding_button);page.encoding_button.setIcon(page.style().standardIcon(W.QStyle.StandardPixmap.SP_FileDialogDetailedView));page.input_toolbar.addWidget(page.encoding_button)
    page.input_toolbar.addStretch(1)
    from ModernArayuz import button
    from AltyaziDisAktar import open_dialog as export_subtitle
    page.quick_save=button('Farklı kaydet…',lambda:export_subtitle(page),'primary',tooltip='SRT, ASS veya WebVTT olarak ayrı dosya dışa aktarın; açık dosya değişmez.');page.quick_save.setIcon(icon('save','white'));page.input_toolbar.addWidget(page.quick_save)
    icons={'Altyazı ekle':'add','Listeden çıkar':'close','Satırı güncelle':'check','Geri al':'undo','Yinele':'redo','Dosyayı kaydet':'save'}
    for control in [page.add_subtitle_button,page.remove_input_button]+actions.controls:
        if control.text() in icons:control.setIcon(icon(icons[control.text()],'white' if control.objectName()=='primary' else None))
    old_queue=page.input_toolbar;page.layout().removeItem(old_queue)
    from Faz6OneriPaneli import open_report
    page.import_suggestions_button=W.QToolButton();page.import_suggestions_button.setText('Öneri raporu')
    page.import_suggestions_button.setToolTip('Harici SRT/VTT/JSON önerilerini salt okunur incele')
    page.import_suggestions_button.clicked.connect(lambda:open_report(page))
    page.file_bar=FileBar(page,[page.add_subtitle_button,page.input_list,page.remove_input_button,page.remove_video_button,page.preview_icon_button,page.encoding_button,page.import_suggestions_button,page.quick_save])
    page.layout().insertWidget(0,page.file_bar);page.input_toolbar=page.file_bar.grid
    old_queue.setParent(None);page._original_input_toolbar=old_queue
    page.layout().setSpacing(8)




def finish_tools(page):
    layout=page.editor_layout
    for toggle,body in [(page.ass_controls['toggle'],page.ass_controls['panel']),(page.transform_toggle,page.transform_body),(page.recap_toggle,page.recap_body)]:
        layout.removeWidget(toggle);layout.removeWidget(body)
    tools=page.transform_body.layout()
    tools.addWidget(page.ass_controls['toggle']);tools.addWidget(page.ass_controls['panel'])
    # Tools belong immediately under the file toolbar, not below the editor.
    # Keep the original widgets/signals, so every action retains its behavior.
    for index,widget in enumerate((page.transform_toggle,page.transform_body,page.recap_toggle,page.recap_body),1):
        page.layout().insertWidget(index,widget)


def white_icon(button):
    pix=button.icon().pixmap(24,24);paint=G.QPainter(pix);paint.setCompositionMode(G.QPainter.CompositionMode.CompositionMode_SourceIn);paint.fillRect(pix.rect(),C.Qt.GlobalColor.white);paint.end();button.setIcon(G.QIcon(pix))


def arrange_video(panel):
    original=panel.body;original.hide();outer=panel.layout();outer.removeWidget(original)
    body=W.QWidget(panel);body.setObjectName('referenceVideo');layout=W.QVBoxLayout(body);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
    panel.body=body;outer.setContentsMargins(0,0,0,0);outer.setSpacing(0);outer.addWidget(body)
    panel.surface.setMaximumHeight(16777215);layout.addWidget(panel.surface,1)
    transport=W.QFrame();transport.setObjectName('referenceTransport');bar=W.QHBoxLayout(transport);bar.setContentsMargins(8,5,8,5);bar.setSpacing(5);transport.setFixedHeight(48)
    for control in (panel.play_button,panel.previous_cue_button,panel.next_cue_button,panel.mute_button):
        control.setFixedSize(28,30);control.setStyleSheet('QPushButton { background: transparent; border: none; padding: 3px; }');white_icon(control);bar.addWidget(control)
    panel.player.playbackStateChanged.connect(lambda *_:white_icon(panel.play_button));panel.audio.mutedChanged.connect(lambda *_:white_icon(panel.mute_button))
    panel.position.setMinimumWidth(60);bar.addWidget(panel.position,1)
    clock=W.QLabel();clock.setObjectName('transportClock');clock.setMinimumWidth(108)
    def update_clock(*_):
        def stamp(ms):
            seconds=max(0,ms)//1000
            return f'{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02}'
        clock.setText(stamp(panel.player.position()) if getattr(panel,'reference_compact',False) else stamp(panel.player.position())+' / '+stamp(panel.player.duration()))
        clock.setToolTip(panel.clock.text())
    panel.player.errorOccurred.connect(lambda error,text:panel.studio.owner.statusBar().showMessage('Video açılamadı: '+text,10000))
    panel.player.positionChanged.connect(update_clock);panel.player.durationChanged.connect(update_clock);update_clock();bar.addWidget(clock)
    white_icon(panel.speed_button);panel.speed_button.setProperty('transportControl',True);panel.speed_button.setMinimumWidth(40);bar.addWidget(panel.speed_button)
    options=W.QToolButton();options.setIcon(icon('settings','white'));options.setToolTip('Video, satır ve iz araçları');options.setAccessibleName('Video, satır ve iz araçları');options.setProperty('transportControl',True);options.setPopupMode(W.QToolButton.ToolButtonPopupMode.InstantPopup)
    menu=W.QMenu(options)
    for text,fn in [('Satıra git',panel.jump_to_cue),('Satırı oynat',panel.play_cue),('Başlangıcı al',lambda:panel.capture_time('start')),('Bitişi al',lambda:panel.capture_time('end')),('5 saniye geri',lambda:panel.seek(panel.player.position()-5000)),('5 saniye ileri',lambda:panel.seek(panel.player.position()+5000))]:menu.addAction(text,fn)
    menu.addSeparator();menu.addAction('Video aç',panel.open_video);menu.addAction('Önizlemeyi kapat',panel.hide_preview)
    details=W.QWidget();form=W.QVBoxLayout(details)
    for widget in (panel.filename,panel.technical_label,panel.embedded_tracks,panel.export_copy_button,panel.volume,panel.message):form.addWidget(widget)
    action=W.QWidgetAction(menu);action.setDefaultWidget(details);menu.addAction(action);options.setMenu(menu);bar.addWidget(options)
    layout.addWidget(transport)
    panel._reference_update_clock=update_clock
    panel.transport=transport;panel.transport_menu=menu;panel.transport_clock=clock;panel.transport_options=options
    panel.setSizePolicy(W.QSizePolicy.Policy.Preferred,W.QSizePolicy.Policy.Preferred)
    body.hide()


def arrange_window(window):
    from ModernArayuz import label
    window.statusBar().setFixedHeight(20)
    workspace=window.studio_workspace;head=workspace.layout().takeAt(0).layout()
    # Keep Phase 1 review actions reachable: the original reference layout
    # discarded every header button except dual-toggle and save-all.
    review_actions = (workspace.compare_button, workspace.speech_button,
                      workspace.review_summary_button)
    toolbar = W.QWidget(workspace)
    toolbar_grid = W.QGridLayout(toolbar)
    toolbar_grid.setContentsMargins(0, 0, 0, 0)
    toolbar_grid.setHorizontalSpacing(8)
    toolbar_grid.setVerticalSpacing(4)
    while head.count():
        item=head.takeAt(0);widget=item.widget()
        if widget:
            if widget in (workspace.dual_toggle,workspace.save_all_button):
                window.studio.input_toolbar.insertWidget(window.studio.input_toolbar.count()-1,widget)
            elif widget in review_actions:
                toolbar_grid.addWidget(widget, 0, review_actions.index(widget))
            else:
                widget.hide()
    head.deleteLater()
    for index in range(3):toolbar_grid.setColumnStretch(index, 1)
    toolbar.setMaximumHeight(54)
    workspace.layout().insertWidget(0, toolbar)
    workspace.review_action_toolbar = toolbar
    tabs=window.page_wrappers['Altyazı Stüdyosu'].takeWidget()
    shell=W.QWidget();shell.setObjectName('workspace');layout=W.QVBoxLayout(shell);layout.setContentsMargins(0,0,0,0);layout.setSpacing(10)
    layout.addWidget(label('Altyazı Stüdyosu','title'));layout.addWidget(tabs,1);window.page_wrappers['Altyazı Stüdyosu'].setWidget(shell);window.studio_shell=shell
    sidebar=window.logo_label.parentWidget();sidebar.setFixedWidth(238);sl=sidebar.layout();sl.removeWidget(window.logo_label);sl.removeWidget(window.brand_name)
    brand=W.QHBoxLayout();brand.setSpacing(10);window.logo_label.setFixedSize(42,42);window.brand_name.setAlignment(C.Qt.AlignmentFlag.AlignVCenter|C.Qt.AlignmentFlag.AlignLeft);brand.addWidget(window.logo_label);brand.addWidget(window.brand_name,1);sl.insertLayout(0,brand)
    for control,name in zip(window.nav.values(),('archive','naming','studio','mkv','operation','recovery')):
        control.setIcon(icon(name,'white' if control.isChecked() else None));control.setIconSize(C.QSize(22,22))
        control.toggled.connect(lambda checked,control=control,name=name:control.setIcon(icon(name,'white' if checked else None)))
    for control,name in [(window.settings_button,'settings'),(window.install_button,'components'),(window.update_button,'update')]:
        control.setIcon(icon(name));control.setProperty('referenceSidebarAction',True);control.setStyleSheet('QPushButton { text-align: left; border-color: transparent; }')

    from OrtakStudioAraclari import SharedStudioTools
    window.shared_studio_tools=SharedStudioTools(window)
    from StudioTurkceDenetim import install as install_turkish_review
    install_turkish_review(window)
    # In dual mode show the active editor's single shared tool strip above both columns.
    tools=window.shared_studio_tools
    tools_layout=workspace.layout()
    tools_layout.removeWidget(tools)
    tools_layout.insertWidget(0,tools)
    window._reference_icons=IconTheme(window)
    window._reference_fit=ViewportFit(window)
    adapt_window(window)


def adapt_window(window):
    if not hasattr(window,'studio_workspace'):return
    workspace=window.studio_workspace
    signature=(window.width(),window.height(),workspace.dual_toggle.isChecked(),W.QApplication.instance().styleSheet(),tuple((id(page),(workspace.primary_scroll if page is workspace.primary else workspace.secondary_scroll).viewport().width()) for page in workspace.editors))
    if getattr(window,'_reference_fit_signature',None)==signature:return
    window._reference_fit_signature=signature
    window.shared_studio_tools.sync(workspace.secondary is not None and workspace.dual_toggle.isChecked())
    apply_scale(window)
    for page in workspace.editors:
        scroll=workspace.primary_scroll if page is workspace.primary else workspace.secondary_scroll
        fit=getattr(window,'_reference_fit',None)
        if fit is not None and id(scroll.viewport()) not in fit.watched:
            scroll.viewport().installEventFilter(fit);fit.watched.add(id(scroll.viewport()))
        available=max(480,scroll.viewport().width())
        compact=workspace.secondary is not None and workspace.dual_toggle.isChecked()
        panel=page.video_panel;panel.reference_compact=compact
        if compact:
            panel.setMinimumWidth(190);panel.surface.setMinimumSize(190,120)
            panel.transport.layout().setContentsMargins(4,3,4,3);panel.transport.layout().setSpacing(2)
            for button in (panel.play_button,panel.previous_cue_button,panel.next_cue_button,panel.mute_button):button.setFixedSize(20,26);button.setIconSize(C.QSize(16,16))
            panel.position.setMinimumWidth(20);panel.transport_clock.setMinimumWidth(34);panel.speed_button.setMinimumWidth(28)
            panel.speed_button.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonIconOnly)
            page.workbench_host.setFixedWidth(max(440,available-34))
            page.row_editor.setFixedWidth(max(440,available-34))
        else:
            panel.transport.layout().setContentsMargins(8,5,8,5);panel.transport.layout().setSpacing(5)
            panel.speed_button.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            page.workbench_host.setMinimumWidth(0);page.workbench_host.setMaximumWidth(16777215)
            page.row_editor.setMinimumWidth(0);page.row_editor.setMaximumWidth(16777215)
        panel._reference_update_clock()
        page.workbench.fit_preview(compact)
        page.file_bar.reflow(available)
        page.row_editor.reflow(max(400,available-34))
        page.row_editor.layout().invalidate();page.row_editor.layout().activate()
        box=page.preview_split.widget(0);box.setMinimumWidth(0);box.layout().invalidate();box.layout().activate()
        page.preview_split.setMinimumWidth(0);page.setMinimumWidth(0);page.layout().invalidate();page.layout().activate()


def apply_scale(window):
    import re
    app=W.QApplication.instance();scale=max(.72,min(1.12,round(min(window.width()/1672,window.height()/940),2)))
    base=app.styleSheet()
    if base:
        scaled=re.sub(r'(font-size:\s*)?(\d+(?:\.\d+)?)px',lambda m:m[0] if m[1] else str(max(1,round(float(m[2])*scale)))+'px',base)
        scaled=re.sub(r'font-size:\s*(\d+)px',lambda match:'font-size: '+str(max(10,int(match[1])))+'px',scaled)
        if window.styleSheet()!=scaled:window.setStyleSheet(scaled)
    window.logo_label.parentWidget().setFixedWidth(max(220,round(238*scale)))
    window._reference_scale=scale
    window.logo_label.setScaledContents(True);window.logo_label.setFixedSize(round(42*scale),round(42*scale))
    for button in window.nav.values():button.setIconSize(C.QSize(round(22*scale),round(22*scale)))
    for page in window.studio_workspace.editors:
        for field in (page.start,page.end):field.setMinimumWidth(round(120*scale));field.setFixedHeight(round(42*scale))
        page.format_action.setMinimumWidth(round(200*scale));page.format_scope.setMinimumWidth(round(140*scale))
        for button in page.insert_row_buttons:button.setMinimumWidth(button.minimumSizeHint().width())
        page.text.setFixedHeight(round(58*scale));page.input_list.setMinimumWidth(round(140*scale));page.input_list.setMaximumWidth(round(320*scale))
        panel=page.video_panel;panel.setMinimumWidth(round(300*scale));panel.surface.setMinimumSize(round(300*scale),round(190*scale));panel.transport.setFixedHeight(round(48*scale))
        for button in (panel.play_button,panel.previous_cue_button,panel.next_cue_button,panel.mute_button):button.setFixedSize(round(28*scale),round(30*scale));button.setIconSize(C.QSize(round(20*scale),round(20*scale)))
        panel.transport_clock.setMinimumWidth(round(108*scale));panel.speed_button.setMinimumWidth(round(40*scale));panel.position.setMinimumWidth(round(60*scale))
