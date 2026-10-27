"""Compact on-demand subtitle formatting picker; preserves the combo action API."""
from PySide6 import QtCore as C, QtWidgets as W
from AltyaziBicimIslemleri import ACTION_GROUPS


class CompactFormatPicker(W.QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName('Metin işlemleri')
        self.setToolTip('Biçim, renk, konum ve düzen seçeneklerini açın.')
        self.popup = W.QFrame(self, C.Qt.WindowType.Popup)
        self.popup.setObjectName('compactFormatPopup')
        self.popup.setAttribute(C.Qt.WidgetAttribute.WA_StyledBackground, True)
        self.popup.setFrameShape(W.QFrame.Shape.StyledPanel)
        outer = W.QVBoxLayout(self.popup)
        outer.setContentsMargins(10, 10, 10, 10)
        header = W.QHBoxLayout()
        header.addWidget(W.QLabel('Metin işlemleri'))
        header.addStretch()
        close = W.QToolButton()
        close.setText('×')
        close.setAccessibleName('Metin işlemlerini kapat')
        close.clicked.connect(self.hidePopup)
        header.addWidget(close)
        outer.addLayout(header)
        self.tabs = W.QTabWidget()
        outer.addWidget(self.tabs)
        self.action_buttons = {}
        self.tab_rows = []
        categories = [
            ('Biçim', ('Yazı biçimi',)),
            ('Renk', ('Renkler',)),
            ('Konum', ('Ekran konumu',)),
            ('İşaret', ('İşaretler',)),
            ('Düzen', ('Harf düzeni', 'Satır düzeni', 'Temizleme')),
        ]
        position_order = ('Üst sola al', 'Üste al', 'Üst sağa al',
                          'Orta sola al', 'Ortaya al', 'Orta sağa al',
                          'Alt sola al', 'Alta al', 'Alt sağa al')
        for title, groups in categories:
            content = W.QWidget()
            grid = W.QGridLayout(content)
            actions = position_order if title == 'Konum' else tuple(a for g in groups for a in ACTION_GROUPS[g])
            columns = 3 if title == 'Konum' else 2
            self.tab_rows.append((len(actions)+columns-1)//columns)
            for index, action in enumerate(actions):
                button = W.QPushButton(action)
                button.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
                button.setMinimumHeight(30)
                button.setToolTip(action + ' · seçilen kapsama uygula')
                button.clicked.connect(lambda checked=False, action=action: self.choose(action))
                grid.addWidget(button, index // columns, index % columns)
                self.action_buttons[action] = button
            grid.setRowStretch((len(actions) + columns - 1) // columns, 1)
            for column in range(columns):
                grid.setColumnStretch(column, 1)
            scroll = W.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(W.QFrame.Shape.NoFrame)
            scroll.setWidget(content)
            self.tabs.addTab(scroll, title)
        hint = W.QLabel('Bir seçeneğe tıklayınca uygulanır. Esc veya dışarı tıklayarak kapatın.')
        hint.setWordWrap(True)
        outer.addWidget(hint)
        self.tabs.currentChanged.connect(lambda _: self.position_popup() if self.popup.isVisible() else None)

    def choose(self, action):
        index = self.findText(action)
        if index < 0 or self.itemData(index) != 'action':
            return
        self.setCurrentIndex(index)
        self.hidePopup()
        self.activated.emit(index)

    def showPopup(self):
        if self.popup.isVisible():
            self.hidePopup()
            return
        self.position_popup()
        self.popup.show()
        self.tabs.setFocus()

    def position_popup(self):
        screen = self.screen().availableGeometry()
        width = min(520, screen.width())
        height = min(300, 120+self.tab_rows[self.tabs.currentIndex()]*36, screen.height())
        point = self.mapToGlobal(C.QPoint(0, self.height()))
        x = max(screen.left(), min(point.x(), screen.right() - width + 1))
        y = point.y()
        if y + height > screen.bottom() + 1:
            y = self.mapToGlobal(C.QPoint(0, 0)).y() - height
        y = max(screen.top(), min(y, screen.bottom() - height + 1))
        self.popup.resize(width, height)
        self.popup.move(x, y)

    def hidePopup(self):
        self.popup.hide()

    def keyPressEvent(self, event):
        if event.key() in (C.Qt.Key.Key_Space, C.Qt.Key.Key_Return, C.Qt.Key.Key_Enter, C.Qt.Key.Key_Down):
            self.showPopup()
            event.accept()
            return
        if event.key() == C.Qt.Key.Key_Escape:
            self.hidePopup()
            return
        super().keyPressEvent(event)
