"""One visible tool area targets the focused subtitle column in dual mode."""
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W

class SharedStudioTools(W.QFrame):
    def __init__(self,window):
        super().__init__();self.window=window;self.workspace=window.studio_workspace;self.panels={};self.enabled=False
        self.setObjectName('referenceEditor');self.setSizePolicy(W.QSizePolicy.Policy.Preferred,W.QSizePolicy.Policy.Fixed)
        body=W.QVBoxLayout(self);body.setContentsMargins(12,6,12,6);body.setSpacing(6)
        self.target=W.QLabel();self.target.setObjectName('muted');body.addWidget(self.target)
        self.stack=W.QStackedWidget();body.addWidget(self.stack);self.workspace.layout().addWidget(self);self.hide()
        W.QApplication.instance().focusChanged.connect(self.follow_focus)
        self.shortcuts=[]
        for key,redo in [('Ctrl+Z',False),('Ctrl+Y',True),('Ctrl+Shift+Z',True)]:
            shortcut=G.QShortcut(G.QKeySequence(key),self);shortcut.setContext(C.Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda redo=redo:self.workspace.active.keyboard_history.apply(redo));self.shortcuts.append(shortcut)
    def sync(self,enabled):
        if enabled:
            for page in self.workspace.editors:
                if page not in self.panels:
                    panel=W.QWidget();layout=W.QVBoxLayout(panel);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
                    page.row_editor.grid.removeItem(page.row_editor.footer);page.row_editor.footer.setParent(None);layout.addLayout(page.row_editor.footer)
                    for widget in (page.transform_toggle,page.transform_body,page.recap_toggle,page.recap_body):
                        page.layout().removeWidget(widget);layout.addWidget(widget)
                    self.panels[page]=panel;self.stack.addWidget(panel);page.shared_tools_panel=panel
                    if not getattr(page,'_shared_tools_wired',False):
                        page.input_list.currentIndexChanged.connect(lambda *_,page=page:self.update_target(page))
                        # Clicking a subtitle row must switch the target even if Qt
                        # retains focus on the shared action buttons.
                        page.lines.cellClicked.connect(lambda *_,page=page:self.select(page))
                        page.lines.currentCellChanged.connect(lambda *_,page=page:self.select(page))
                        page.text.cursorPositionChanged.connect(lambda page=page:self.select(page) if page.text.hasFocus() else None)
                        page._shared_tools_wired=True
            self.enabled=True;self.show();self.select(self.workspace.active)
        elif self.enabled:
            self.enabled=False
            for page,panel in self.panels.items():
                layout=panel.layout();layout.removeItem(page.row_editor.footer);page.row_editor.footer.setParent(None);page.row_editor.grid.addLayout(page.row_editor.footer,3,0,1,3)
                for widget in (page.transform_toggle,page.transform_body,page.recap_toggle,page.recap_body):
                    layout.removeWidget(widget);page.layout().insertWidget(1 if widget is page.transform_toggle else (2 if widget is page.transform_body else (3 if widget is page.recap_toggle else 4)),widget)
                self.stack.removeWidget(panel);panel.deleteLater()
            self.panels.clear();self.hide();self.workspace.active=self.workspace.primary
    def select(self,page):
        if not self.enabled or page not in self.panels:return
        self.workspace.active=page
        if self.stack.currentWidget() is not self.panels[page]:self.stack.setCurrentWidget(self.panels[page])
        self.update_target(page)
    def update_target(self,page):
        if self.enabled and page is self.workspace.active:
            self.target.setText('Etkin altyazı: '+(page.path.name if page.path else 'Dosya seçilmedi'))
    def follow_focus(self,old,current):
        if current is None or not self.enabled:return
        for page,panel in self.panels.items():
            if current is page or page.isAncestorOf(current) or current is panel or panel.isAncestorOf(current):self.select(page);return
    def resizeEvent(self,event):
        direction=W.QBoxLayout.Direction.TopToBottom if self.width()<1200 else W.QBoxLayout.Direction.LeftToRight
        for page in self.panels:page.row_editor.footer.setDirection(direction)
        super().resizeEvent(event)
