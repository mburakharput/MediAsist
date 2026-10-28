"""Compact on-demand subtitle formatting picker; preserves the combo action API."""
from PySide6 import QtCore as C, QtWidgets as W
from AltyaziBicimIslemleri import ACTION_GROUPS, SYMBOLS, COLOR_VALUES

def group_symbol(action):return action in SYMBOLS


class CompactFormatPicker(W.QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName('Metin işlemleri')
        self.setToolTip('Biçim, renk, konum ve düzen seçeneklerini açın.')
        self.popup = W.QFrame(self, C.Qt.WindowType.Popup)
        self.popup.setObjectName('compactFormatPopup')
        self.popup.setAttribute(C.Qt.WidgetAttribute.WA_StyledBackground, True)
        self.popup.setFrameShape(W.QFrame.Shape.StyledPanel)
        # Match the host palette instead of presenting an unstyled floating window.
        self.popup.setStyleSheet('''
            QFrame#compactFormatPopup { background: palette(window); border: 1px solid palette(mid); border-radius: 8px; }
            QTabWidget::pane { border: none; background: palette(window); }
            QTabBar::tab { padding: 8px 12px; }
            QPushButton { padding: 6px 8px; min-height: 28px; }
            QScrollArea { border: none; background: transparent; }
        ''')
        outer = W.QVBoxLayout(self.popup)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSizeConstraint(W.QLayout.SizeConstraint.SetNoConstraint)
        self.popup.setAttribute(C.Qt.WidgetAttribute.WA_NoMouseReplay,True)
        self.tabs = W.QTabWidget()
        outer.addWidget(self.tabs)
        self.action_buttons = {}
        self.tab_rows = []
        self.popup_grids=[]
        W.QApplication.instance().installEventFilter(self)
        categories = [
            ('Biçim', ('Yazı biçimi',)),
            ('Renk', ('Renkler',)),
            ('Konum', ('Ekran konumu',)),
            ('İşaret', ('İşaretler',)),
            ('Simge', ('Simgeler',)),
            ('Düzen', ('Harf düzeni', 'Satır düzeni')),
        ]
        position_order = ('Üst sola al', 'Üste al', 'Üst sağa al',
                          'Orta sola al', 'Ortaya al', 'Orta sağa al',
                          'Alt sola al', 'Alta al', 'Alt sağa al')
        for title, groups in categories:
            content = W.QWidget()
            grid = W.QGridLayout(content)
            actions = position_order+('Konumu kaldır',) if title == 'Konum' else tuple(a for g in groups for a in ACTION_GROUPS[g])
            self.popup_grids.append((grid,actions,title))
            grid.setContentsMargins(2,2,2,2);grid.setHorizontalSpacing(4)
            columns = 3 if title == 'Konum' else 2
            offset=1 if title=='Renk' else 0
            if title=='Renk':
                flags=W.QWidget();row=W.QHBoxLayout(flags);row.setContentsMargins(0,0,0,0)
                self.color_bold=W.QCheckBox('Kalın');self.color_italic=W.QCheckBox('İtalik')
                row.addWidget(self.color_bold);row.addWidget(self.color_italic);grid.addWidget(flags,0,0,1,columns)
            self.tab_rows.append(offset+(len(actions)+columns-1)//columns+(1 if title=='Renk' else 0))
            for index, action in enumerate(actions):
                button = W.QPushButton(action.replace("&","&&"))
                button.setAccessibleName(action)
                button.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
                button.setMinimumHeight(30)
                button.setToolTip(action + (' · imlece ekle; seçili metin varsa değiştir' if group_symbol(action) else ' · seçilen kapsama uygula'))
                button.clicked.connect(lambda checked=False, action=action: self.choose(action))
                grid.addWidget(button, offset+index // columns, index % columns)
                self.action_buttons[action] = button
            last=offset+(len(actions)+columns-1)//columns
            if title=='Renk':
                self.color_custom_button=W.QPushButton('Diğer renk…');self.color_custom_button.clicked.connect(self.choose_custom_color)
                grid.addWidget(self.color_custom_button,last,0,1,columns);last+=1
            grid.setRowStretch(last,1)
            for column in range(columns):
                grid.setColumnStretch(column, 1)
            scroll = W.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(W.QFrame.Shape.NoFrame)
            scroll.setWidget(content)
            self.tabs.addTab(scroll, title)
        hint = W.QLabel('Bir seçeneğe tıklayınca uygulanır. Esc, aynı kutu veya dışarı tıklayarak kapatın.')
        hint.setWordWrap(True)
        outer.addWidget(hint)
        self.tabs.currentChanged.connect(lambda _: self.position_popup() if self.popup.isVisible() else None)

    def color_options(self):
        action=self.currentText();color=COLOR_VALUES.get(action)
        if action.startswith('Özel renk #'):color=action.removeprefix('Özel renk ')
        if color is None:return None
        return dict(color=color,bold=self.color_bold.isChecked(),italic=self.color_italic.isChecked())

    def choose_custom_color(self):
        from PySide6 import QtGui as G
        self.hidePopup()
        color=W.QColorDialog.getColor(G.QColor('#ffffff'),self,'Altyazı yazı rengi')
        if not color.isValid():return
        action='Özel renk '+color.name()
        if self.findText(action)<0:self.addItem(action,'action')
        self.choose(action)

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
        # The selector is narrower than the actions it contains. Give its anchored
        # popup an independent usable width, limited by the actual screen.
        width = min(max(420, self.width()), max(220, screen.width()-24), 520)
        for grid,actions,title in self.popup_grids:
            columns=3 if title=='Konum' else 2
            available=max(20,(width-34-(columns-1)*4)//columns)
            for action in actions:
                button=self.action_buttons[action];metrics=button.fontMetrics();lines=[];line='';limit=max(8,available-10)
                for word in action.split():
                    if line and metrics.horizontalAdvance(line+' '+word)<=limit:line+=' '+word;continue
                    if line:lines.append(line);line=''
                    while word and metrics.horizontalAdvance(word)>limit:
                        cut=1
                        while cut<len(word) and metrics.horizontalAdvance(word[:cut+1])<=limit:cut+=1
                        lines.append(word[:cut]);word=word[cut:]
                    line=word
                if line:lines.append(line)
                button.setText('\n'.join(lines).replace('&','&&'));button.setFixedWidth(available);button.setMinimumHeight(max(30,len(lines)*metrics.height()+8))
        self.popup.setFixedWidth(width)
        height = min(360, 120+self.tab_rows[self.tabs.currentIndex()]*36, max(160,screen.height()-24))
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

    def eventFilter(self,watched,event):
        if self.popup.isVisible() and event.type()==C.QEvent.Type.MouseButtonPress:
            point=event.globalPosition().toPoint()
            if self.rect().contains(self.mapFromGlobal(point)):
                self.hidePopup();return True
            if not self.popup.rect().contains(self.popup.mapFromGlobal(point)):self.hidePopup()
        return super().eventFilter(watched,event)

    def keyPressEvent(self, event):
        if event.key() in (C.Qt.Key.Key_Space, C.Qt.Key.Key_Return, C.Qt.Key.Key_Enter, C.Qt.Key.Key_Down):
            self.showPopup()
            event.accept()
            return
        if event.key() == C.Qt.Key.Key_Escape:
            self.hidePopup()
            return
        super().keyPressEvent(event)
