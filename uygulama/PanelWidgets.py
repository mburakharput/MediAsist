"""Forms and confirmations embedded in the main workspace; native file pickers stay native."""
import weakref
from PySide6 import QtCore as C, QtWidgets as Qt
_owner_ref = None

def register(owner):
    global _owner_ref
    _owner_ref = weakref.ref(owner)

def owner_for(widget=None):
    current = widget
    while current is not None:
        if hasattr(current, 'stack') and hasattr(current, 'nav'):
            return current
        current = current.parentWidget() if isinstance(current, Qt.QWidget) else None
    owner = _owner_ref() if _owner_ref else None
    try:
        return owner if owner is not None and hasattr(owner, 'stack') else None
    except RuntimeError:
        return None

def embedded_exec(dialog):
    owner = owner_for(dialog)
    if owner is None:
        return int(Qt.QDialog.DialogCode.Rejected)
    previous = owner.stack.currentWidget()
    previous_focus = owner.focusWidget()
    original_parent = dialog.parentWidget()
    original_enabled = previous.isEnabled()
    controls = list(owner.nav.values()) + list(getattr(owner, 'sidebar_controls', []))
    enabled = [(control, control.isEnabled()) for control in controls]
    host = Qt.QWidget();host.setObjectName("workspace")
    layout = Qt.QVBoxLayout(host);layout.setContentsMargins(18,18,18,18);layout.setSpacing(14)
    bar=Qt.QHBoxLayout();title=Qt.QLabel(dialog.windowTitle());title.setWordWrap(True);title.setObjectName('section');bar.addWidget(title,1)
    close=Qt.QPushButton('Vazgeç / geri dön');close.clicked.connect(dialog.reject);bar.addWidget(close);layout.addLayout(bar)
    dialog.setParent(host, C.Qt.WindowType.Widget)
    dialog.setMinimumSize(0,0);dialog.setMaximumSize(16777215,16777215)
    expanding=bool(dialog.findChildren(Qt.QTableView) or dialog.findChildren(Qt.QTreeView) or dialog.findChildren(Qt.QListWidget))
    layout.addWidget(dialog,1 if expanding else 0)
    if not expanding:layout.addStretch(1)
    scroll=Qt.QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(host)
    owner.stack.addWidget(scroll);owner.stack.setCurrentWidget(scroll)
    previous.setEnabled(False)
    for control,_ in enabled:control.setEnabled(False)
    panels=getattr(owner,'_inline_panels',None)
    if panels is None:panels=[];owner._inline_panels=panels
    panels.append(dialog)
    loop=C.QEventLoop();result=[int(Qt.QDialog.DialogCode.Rejected)]
    def finished(code):
        result[0]=int(code);loop.quit()
    dialog.finished.connect(finished)
    dialog.setResult(int(Qt.QDialog.DialogCode.Rejected))
    dialog.show();dialog.setFocus()
    try:
        loop.exec()
    finally:
        dialog.finished.disconnect(finished)
        dialog.setParent(original_parent,C.Qt.WindowType.Widget);dialog.hide()
        panels.remove(dialog)
        owner.stack.setCurrentWidget(previous)
        previous.setEnabled(original_enabled)
        for control,was_enabled in enabled:control.setEnabled(was_enabled)
        if previous_focus is not None:
            try:
                if previous_focus.isVisible() and previous_focus.isEnabled():
                    previous_focus.setFocus(C.Qt.FocusReason.OtherFocusReason)
            except RuntimeError:
                pass
        owner.stack.removeWidget(scroll);scroll.deleteLater()
    return result[0]

class Dialog(Qt.QDialog):
    def __init__(self,parent=None,*args,**kwargs):
        super().__init__(parent,*args,**kwargs)
        self.setWindowFlags(C.Qt.WindowType.Widget)
        self.hide()
    def exec(self):
        return embedded_exec(self)

class MessageBox(Qt.QMessageBox):
    def exec(self):
        return embedded_exec(self)
    @classmethod
    def _notice(cls,parent,title,text,level):
        owner=owner_for(parent)
        if owner is not None:
            owner.show_notice(title,text,level)
        return cls.StandardButton.Ok
    @classmethod
    def information(cls,parent,title,text,*args,**kwargs):
        return cls._notice(parent,title,text,'info')
    @classmethod
    def warning(cls,parent,title,text,*args,**kwargs):
        return cls._notice(parent,title,text,'warning')
    @classmethod
    def critical(cls,parent,title,text,*args,**kwargs):
        return cls._notice(parent,title,text,'warning')
    @classmethod
    def question(cls,parent,title,text,buttons=Qt.QMessageBox.StandardButton.Yes|Qt.QMessageBox.StandardButton.No,defaultButton=Qt.QMessageBox.StandardButton.NoButton):
        box=cls(parent);box.setWindowTitle(title);box.setText(text);box.setStandardButtons(buttons)
        fallback=cls.StandardButton.Cancel if buttons & cls.StandardButton.Cancel else cls.StandardButton.No if buttons & cls.StandardButton.No else cls.StandardButton.NoButton
        box.setDefaultButton(defaultButton if defaultButton!=cls.StandardButton.NoButton else fallback)
        answer=box.exec()
        return cls.StandardButton(answer) if answer else fallback

class InputDialog(Qt.QInputDialog):
    def exec(self):
        return embedded_exec(self)
    @classmethod
    def getText(cls,parent,title,label,echo=Qt.QLineEdit.EchoMode.Normal,text='',flags=C.Qt.WindowType.Widget,inputMethodHints=C.Qt.InputMethodHint.ImhNone):
        dialog=cls(parent);dialog.setWindowTitle(title);dialog.setLabelText(label);dialog.setTextValue(text);dialog.setTextEchoMode(echo)
        accepted=dialog.exec()==int(Qt.QDialog.DialogCode.Accepted)
        return dialog.textValue(),accepted
    @classmethod
    def getItem(cls,parent,title,label,items,current=0,editable=True,flags=C.Qt.WindowType.Widget,inputMethodHints=C.Qt.InputMethodHint.ImhNone):
        dialog=cls(parent);dialog.setWindowTitle(title);dialog.setLabelText(label);dialog.setComboBoxItems(items);dialog.setComboBoxEditable(editable)
        if items:dialog.setTextValue(items[max(0,min(current,len(items)-1))])
        accepted=dialog.exec()==int(Qt.QDialog.DialogCode.Accepted)
        return dialog.textValue(),accepted

class WidgetProxy:
    QDialog=Dialog
    QMessageBox=MessageBox
    QInputDialog=InputDialog
    def __getattr__(self,name):
        return getattr(Qt,name)

W=WidgetProxy()
