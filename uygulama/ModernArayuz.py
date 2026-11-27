"""MediAsist Qt desktop UI. Uses the existing, tested file-operation engine."""
import copy
import json
import os
import re
import sys
from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W, QtSvg  # Load the SVG runtime before stylesheet image plugins.
import shiboken6
from PanelWidgets import W
from Profiller import FIELDS, DEFAULTS, FOLDERS, META, LABELS, metadata, target_for, validate, execute, save_profiles
from EsAltyazi import companion_jobs

from Yollar import ANA_KLASOR as BASE, KAYNAK_KLASORU as ASSETS
PROFILE_FILE = BASE / 'Ayarlar' / 'profiller.json'
STYLE = '''
QWidget { font-family: "Segoe UI", "Calibri"; font-size: 10pt; color: #17324d; }
QMainWindow, QWidget#workspace { background: #f5f8fb; }
QFrame#sidebar { background: white; border: none; }
QFrame#card { background: white; border: 1px solid #e4ebf1; border-radius: 16px; }
QFrame#hero { background: #315e70; border-radius: 18px; }
QFrame#preview { background: #edfafa; border: 1px solid #c9eeee; border-radius: 12px; }
QLabel { background: transparent; border: none; }
QLabel#title { font-size: 18pt; font-weight: 600; color: #102e49; }
QLabel#brandName { font-size: 15pt; font-weight: 700; color: #102e49; }
QLabel#section { font-size: 12pt; font-weight: 600; }
QLabel#muted { color: #647b8c; font-size: 9pt; }
QLabel#eyebrow { color: #009eae; font-size: 9pt; font-weight: 600; }
QPushButton { background: #eef8fa; border: 1px solid #b6dfe5; border-radius: 11px; padding: 7px 12px; font-weight: 500; color: #4d677d; }
QPushButton:hover { background: #e0f6f8; border-color: #70a9bc; }
QPushButton:pressed, QPushButton#primary:pressed, QPushButton#accent:pressed, QPushButton#nav:pressed { background: #315e70; color: white; border: 1px solid #315e70; }
QPushButton#primary, QPushButton#accent { background: #eef8fa; border: 1px solid #b6dfe5; color: #4d677d; }
QPushButton#primary:hover, QPushButton#accent:hover { background: #e0f6f8; border-color: #70a9bc; }
QPushButton:focus { border: 2px solid #70a9bc; padding: 8px 13px; }
QPushButton:disabled { background: #f0f5f8; color: #7c8d9e; border: 1px solid #e0e8ee; }
QPushButton#primary:disabled { background: #e0e8ee; color: #657c90; }

QPushButton#sidebar_action { text-align: center; background: #eef8fa; border: 1px solid #b6dfe5; border-radius: 10px; padding: 7px 10px; color: #4d677d; font-weight: 500; }
QPushButton#sidebar_action:hover { background: #e0f6f8; border-color: #70a9bc; }
QPushButton#sidebar_action:checked { background: #d4f4f7; border-color: #00a8b8; color: #07586b; font-weight: 600; }
QPushButton#nav { text-align: left; background: #e6f8fa; border: 1px solid transparent; border-radius: 9px; padding: 14px 16px; color: #0098ab; font-weight: 500; }
QPushButton#nav:checked { border: 1px solid #007d91; border-left: 4px solid #00b9cc; background: #007f92; color: white; font-weight: 600; padding-left: 13px; }
QPushButton#nav:hover { background: #e0f6f8; border: 1px solid #b6dfe5; }
QPushButton#nav:checked:hover { background: #006b7b; border-color: #006b7b; border-left-color: #00b9cc; color: white; }
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox { background: white; border: 1px solid #dde6ed; border-radius: 10px; padding: 8px 12px; selection-background-color: #bcecf1; }
QComboBox:focus, QLineEdit:focus, QTextEdit:focus { border: 1px solid #00b9cc; }
QComboBox::drop-down { width: 25px; border: none; }
QAbstractSpinBox QLineEdit { padding: 0; border: none; background: transparent; }
QComboBox::down-arrow { image: url("DOWN_ICON"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: white; selection-background-color: #e6f8fa; padding: 6px; }
QCheckBox { spacing: 10px; padding: 3px 0; }
QCheckBox::indicator, QListWidget::indicator, QTableView::indicator { width: 17px; height: 17px; border: 1px solid #c9d8e2; border-radius: 5px; background: white; }
QCheckBox::indicator:checked, QListWidget::indicator:checked, QTableView::indicator:checked { background: #5c9c9f; border-color: #4a858a; image: url("CHECK_ICON"); }
QListWidget { background: white; border: none; outline: none; padding: 0; }
QListWidget::item { border: 1px solid #e5edf2; border-radius: 9px; margin: 3px 0; padding: 10px; }
QListWidget::item:selected { background: #edfafa; color: #12465d; border-color: #b9e7ec; }
QListWidget::item:hover { background: #f5fafc; }
QTableWidget { background: white; border: none; gridline-color: transparent; outline: none; selection-background-color: #e9f7fa; selection-color: #17324d; }
QTableWidget::item { padding: 8px; border-bottom: 1px solid #edf2f6; }
QHeaderView::section { background: #f8fafc; color: #647b8c; border: none; border-bottom: 1px solid #e6edf2; padding: 10px; font-size: 9pt; font-weight: 600; }
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { width: 13px; background: #f0f5f8; margin: 0; border-radius: 6px; }
QScrollBar::handle:vertical { background: #a8c5d2; border-radius: 5px; min-height: 36px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: #70a9bc; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { height: 12px; background: #f0f5f8; border-radius: 6px; }
QScrollBar::handle:horizontal { background: #a8c5d2; border-radius: 5px; min-width: 36px; margin: 2px; }
QScrollBar::handle:horizontal:hover { background: #70a9bc; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QProgressBar { background: #edf3f7; border: none; border-radius: 6px; text-align: center; color: #17324d; }
QProgressBar::chunk { background: #8bcaca; border-radius: 6px; }
QTextEdit, QPlainTextEdit { background: #f8fafc; border: 1px solid #e4edf2; border-radius: 10px; padding: 14px; font-size: 11pt; }
QSplitter::handle { background: transparent; width: 15px; }
QStatusBar { background: #f5f8fb; color: #7d8e9d; font-size: 8pt; border: none; }
QDialog { background: #f5f8fb; }
QToolTip { background: #f0f7fa; color: #29485e; border: 1px solid #cfdee7; border-radius: 6px; padding: 5px 8px; font-size: 9pt; }
QTabWidget::pane { border: none; background: transparent; }
QTabBar::tab { background: #edf3f7; color: #6b8195; border: none; padding: 8px 14px; margin: 0 6px 6px 0; border-radius: 9px; }
QTabBar::tab:selected { background: #e0f6f8; color: #008fa5; border-bottom: 2px solid #00b9cc; font-weight: 600; }
QFrame#compactFormatPopup { background: #f5f8fb; border: 1px solid #b6dfe5; border-radius: 10px; }
QFrame#compactFormatPopup QTabBar::tab { padding: 7px 10px; margin: 0 3px 4px 0; }
QFrame#compactFormatPopup QPushButton { padding: 6px 8px; }
QMenu { background: white; border: 1px solid #e0e9ef; padding: 8px; border-radius: 8px; }
QMenu::item { padding: 10px 18px; border-radius: 5px; }
QMenu::item:selected { background: #e6f8fa; }
QPushButton:pressed, QPushButton#primary:pressed, QPushButton#accent:pressed, QPushButton#nav:pressed { background: #315e70; color: white; border: 1px solid #315e70; }
'''

from GorselTema import REFERENCE_STYLE
STYLE += REFERENCE_STYLE

def label(text, role=None, wrap=False):
    item = W.QLabel(text)
    if role: item.setObjectName(role)
    item.setWordWrap(wrap or role in ('muted','title'))
    return item

def button(text, command, role=None, tooltip=None):
    item = W.QPushButton(text)
    if role: item.setObjectName(role)
    item.setCursor(C.Qt.CursorShape.PointingHandCursor)
    item.clicked.connect(command)
    from ArayuzAciklamalari import button_help
    help_text = tooltip or button_help(text)
    if help_text: item.setToolTip(help_text)
    item.setAccessibleName(text)
    if help_text: item.setAccessibleDescription(help_text)
    return item


class ActionGrid(W.QGridLayout):
    """Related actions keep their reference columns while the window scales."""
    def __init__(self,controls,columns=None):
        super().__init__();self.setHorizontalSpacing(10);self.setVerticalSpacing(8)
        self.reference_columns=columns
        self.controls=list(controls);self._columns=None;self.reflow()

    def set_controls(self,controls):
        while self.count():self.takeAt(0)
        self.controls=list(controls);self._columns=None;self.reflow()

    def reflow(self, available=None):
        count=len(self.controls)
        preferred=self.reference_columns or (count if count<=4 else min(4,(count+1)//2))
        columns=max(1,preferred)
        if available is not None:
            while columns>1:
                widths=[max((control.minimumSizeHint().width() for control in self.controls[i::columns]),default=0)
                        for i in range(columns)]
                if sum(widths)+(columns-1)*self.horizontalSpacing()<=available:break
                columns-=1
        if columns==self._columns:return
        for control in self.controls:self.removeWidget(control)
        for index in range(max(4,self._columns or 0)):
            self.setColumnStretch(index,0)
        for i,control in enumerate(self.controls):self.addWidget(control,i//columns,i%columns)
        for index in range(columns):self.setColumnStretch(index,1)
        self._columns=columns



def card(role='card'):
    frame = W.QFrame(); frame.setObjectName(role)
    layout = W.QVBoxLayout(frame); layout.setContentsMargins(16, 14, 16, 14); layout.setSpacing(10)
    return frame, layout

def combo(values, changed=None):
    control = W.QComboBox(); control.addItems(values)
    if changed: control.currentTextChanged.connect(changed)
    return control

def table(headers):
    view = W.QTableWidget(0, len(headers)); view.setHorizontalHeaderLabels(headers)
    view.verticalHeader().hide(); view.setShowGrid(False)
    view.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
    view.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection)
    view.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
    view.horizontalHeader().setStretchLastSection(True)
    view.verticalHeader().setDefaultSectionSize(46)
    view.setContextMenuPolicy(C.Qt.ContextMenuPolicy.CustomContextMenu)
    def menu(position):
        actions=W.QMenu(view)
        search=actions.addAction('Satırları filtrele…');reset=actions.addAction('Tüm satırları göster');export=actions.addAction('Görünen satırları CSV kaydet…')
        choice=actions.exec(view.viewport().mapToGlobal(position))
        if choice is search:
            text,ok=W.QInputDialog.getText(view,'Tablo filtresi','Aranacak metin:')
            if ok:
                for row in range(view.rowCount()):view.setRowHidden(row,bool(text) and not any(text.casefold() in (view.item(row,col).text() if view.item(row,col) else '').casefold() for col in range(view.columnCount())))
        elif choice is reset:
            for row in range(view.rowCount()):view.setRowHidden(row,False)
        elif choice is export:
            name,_=W.QFileDialog.getSaveFileName(view,'Tabloyu kaydet','','CSV (*.csv)')
            if name:
                try:
                    import csv,io
                    from GuvenliDosya import exclusive_write
                    output=io.StringIO(newline='');writer=csv.writer(output,delimiter=';')
                    def cell(value):return "'"+value if value.startswith(('=','+','-','@')) else value
                    writer.writerow([view.horizontalHeaderItem(i).text() for i in range(view.columnCount())])
                    for row in range(view.rowCount()):
                        if not view.isRowHidden(row):writer.writerow([cell(view.item(row,col).text() if view.item(row,col) else '') for col in range(view.columnCount())])
                    exclusive_write(Path(name),output.getvalue().encode('utf-8-sig'))
                except Exception as exc:W.QMessageBox.warning(view,'CSV kaydedilemedi',str(exc))
    view.customContextMenuRequested.connect(menu)
    return view

class DropTable(W.QTableWidget):
    pathsDropped = C.Signal(list)
    def __init__(self):
        super().__init__(0, 4); self.setAcceptDrops(True)
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls(): event.acceptProposedAction()
    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls(): event.acceptProposedAction()
    def dropEvent(self, event):
        self.pathsDropped.emit([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]); event.acceptProposedAction()

class NamingPage(W.QWidget):
    def __init__(self, owner):
        super().__init__(); self.owner = owner; self.rows = []; self.profiles = copy.deepcopy(DEFAULTS)
        self.extras = {}; self.loading = True; self.updating = False
        self.load_error = ''
        if PROFILE_FILE.exists():
            try:
                saved = json.loads(PROFILE_FILE.read_text(encoding='utf-8'))
                if not isinstance(saved, dict): raise ValueError('Profil dosyası geçersiz')
                self.profiles.update(saved)
            except Exception as exc: self.load_error = str(exc)
        outer = W.QVBoxLayout(self); outer.setContentsMargins(0,0,0,0); outer.setSpacing(14)
        head = W.QHBoxLayout(); titles = W.QVBoxLayout()
        self.title = label('İsimlendirme tasarımcısı', 'title'); titles.addWidget(self.title)
        titles.addWidget(label('Dosya adlarını uygulamadan önce önizleyin.', 'muted'))
        head.addLayout(titles,1); outer.addLayout(head)
        # All primary file-entry actions share the left-aligned row below the title.
        self.file_entry_toolbar=W.QHBoxLayout();self.file_entry_toolbar.setSpacing(8)
        self.add_button=button('Dosya / klasör / ZIP / RAR ekle',self.add,'primary')
        self.file_entry_toolbar.addWidget(self.add_button);self.file_entry_toolbar.addStretch()
        outer.addLayout(self.file_entry_toolbar)
        split = W.QHBoxLayout(); split.setSpacing(14); outer.addLayout(split, 1)
        main = W.QVBoxLayout(); main.setSpacing(12); split.addLayout(main, 1)
        files, fl = card(); main.addWidget(files, 1)
        fl.setSpacing(9); self.file_tools_layout = fl
        row = W.QHBoxLayout(); row.addWidget(label('Dosyalarınız', 'section')); row.addStretch()
        self.count = label('0 dosya', 'muted'); row.addWidget(self.count); fl.addLayout(row)
        self.apply_button = button('Onayla ve uygula', self.apply, 'primary')
        self.files = DropTable(); self.files.setHorizontalHeaderLabels(['', 'MEVCUT DOSYA', 'YENİ AD / HEDEF', 'DURUM'])
        self.files.verticalHeader().hide(); self.files.setShowGrid(False)
        self.files.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.files.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.files.verticalHeader().setDefaultSectionSize(46)
        self.files.setMinimumHeight(230)
        self.files.setVerticalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.files.setVerticalScrollMode(W.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.files.horizontalHeader().setSectionResizeMode(1, W.QHeaderView.ResizeMode.Stretch)
        self.files.horizontalHeader().setSectionResizeMode(2, W.QHeaderView.ResizeMode.Stretch)
        self.files.setColumnWidth(0, 40); self.files.setColumnWidth(3, 125)
        self.files.cellDoubleClicked.connect(lambda r,c: self.edit_row(r)); self.files.itemChanged.connect(self.check_changed)
        self.files.currentCellChanged.connect(self.show_selected_preview)
        self.files.pathsDropped.connect(owner.handle_dropped_paths)
        fl.addWidget(self.files, 1)
        self.empty = label('Dosya, klasör veya ZIP / RAR sürükleyin\nveya “Dosya / klasör / ZIP / RAR ekle” ile başlayın.', 'muted')
        self.empty.setAlignment(C.Qt.AlignmentFlag.AlignCenter); fl.addWidget(self.empty)
        actions = ActionGrid([button('Bilgileri düzenle', self.edit_selected),button('İşaretlileri listeden çıkar', self.remove),self.apply_button])
        self.file_actions=actions
        fl.addLayout(actions)
        fieldcard, fieldlayout = card(); main.addWidget(fieldcard)
        fieldlayout.setContentsMargins(20,12,20,12);fieldlayout.setSpacing(8)
        fieldhead = W.QHBoxLayout(); fieldhead.addWidget(label('Dosya adı düzeni', 'section')); fieldhead.addStretch()
        self.component_button=button('Bileşenleri düzenle',self.edit_components);fieldhead.addWidget(self.component_button);fieldlayout.addLayout(fieldhead)
        self.component_summary=label('','muted');self.component_summary.setSizePolicy(W.QSizePolicy.Policy.Ignored,W.QSizePolicy.Policy.Preferred);fieldlayout.addWidget(self.component_summary)
        self.components_dialog=W.QDialog(self);self.components_dialog.setWindowTitle('Dosya adı bileşenleri');self.components_dialog.resize(620,700)
        editor_layout=W.QVBoxLayout(self.components_dialog);editor_layout.setContentsMargins(24,24,24,24);editor_layout.setSpacing(14);editor_layout.addWidget(label('Sürükleyin, sıralayın, kullanacaklarınızı seçin.','section'))
        editor_layout.addWidget(label('Değişiklikler önizlemede gösterilir.','muted',True))
        self.fields = W.QListWidget(); self.fields.setDragDropMode(W.QAbstractItemView.DragDropMode.InternalMove)
        self.fields.setDefaultDropAction(C.Qt.DropAction.MoveAction)
        self.fields.itemChanged.connect(self.refresh); self.fields.model().rowsMoved.connect(self.refresh)
        editor_layout.addWidget(self.fields, 1)
        fieldbuttons = W.QHBoxLayout(); fieldbuttons.addWidget(button('↑ Yukarı', lambda: self.move_field(-1))); fieldbuttons.addWidget(button('↓ Aşağı', lambda: self.move_field(1)));fieldbuttons.addStretch();fieldbuttons.addWidget(button('Tamam',self.components_dialog.accept,'primary'));editor_layout.addLayout(fieldbuttons)
        preview, pl = card('preview'); main.addWidget(preview)
        pl.setContentsMargins(20,14,20,14);pl.setSpacing(8)
        pl.addWidget(label('CANLI ÖNİZLEME', 'eyebrow')); self.preview_text = label('', None, True)
        self.preview_text.setObjectName('previewName'); pl.addWidget(self.preview_text)
        self.preview_note = label('Örnek dosya · gerçek dosyalara işlem yapılmaz', 'muted'); pl.addWidget(self.preview_note)
        right, rl = card()
        right.setSizePolicy(W.QSizePolicy.Policy.Preferred, W.QSizePolicy.Policy.Maximum)
        self.profile_panel=right; self.content_split=split; split.addWidget(right)
        split.setAlignment(right,C.Qt.AlignmentFlag.AlignTop)
        rl.setSpacing(6);rl.setContentsMargins(16,16,16,16)
        rl.addWidget(label('Profil ayarları', 'section'))
        self.kind = combo(['Dizi','Film'], self.change_kind)
        self.profile = combo(list(self.profiles)); self.profile.setEditable(False);self.profile.addItem('Yeni profil oluştur…','create_profile');self.profile.activated.connect(self.profile_activated);self._profile_name=self.profile.currentText()
        self.profile.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.profile.setMinimumContentsLength(14)
        self.profile.currentTextChanged.connect(self.profile.setToolTip)
        self.profile.setToolTip(self.profile.currentText())
        self.separator = combo([' - ','.',' ','_'], self.refresh)
        self.group_separator=combo(['-','.','Bileşen ayırıcısı'],self.refresh)
        self.folder = combo(FOLDERS, self.refresh)
        for text, control in [('İçerik türü',self.kind),('İsimlendirme profili',self.profile),('Bileşen ayırıcı',self.separator),('Yayıncı öncesi ayırıcı',self.group_separator)]:
            rl.addWidget(label(text,'muted')); rl.addWidget(control)
        self.folder.hide()
        rl.addWidget(label('Dosyalar mevcut klasörlerinde kalır. Klasör taşıma için Arşiv Düzenleyici’yi kullanın.','muted',True))
        self.year = W.QCheckBox('Yayın yılını paranteze al'); self.year.toggled.connect(self.refresh); rl.addWidget(self.year)
        self.sync_title=W.QCheckBox('MKV iç başlığını eşitle');self.sync_title.setToolTip('Adlandırırken MKV iç başlığını da eşitle.');rl.addWidget(self.sync_title)
        self.subtitles = W.QCheckBox('Altyazıyı videoyla adlandır'); self.subtitles.toggled.connect(self.refresh); self.subtitles.setToolTip('Aynı klasörde videoyla aynı temel adı taşıyan altyazılar yeni video adına uyar. Adları farklıysa Altyazı Stüdyosu → Video–altyazı eşleştir bölümünü kullanın.'); rl.addWidget(self.subtitles)
        rl.addWidget(label('Eş altyazı adları birlikte güncellenir.','muted',True))
        rl.addWidget(button('Eşleşen altyazıları incele', self.subtitle_preview))
        rl.addWidget(button('Seçili profili güncelle', self.save_profile))
        rl.addStretch()
        from ProfilYerlesimi import group_options
        group_options(self,rl)
        self.notice = label('Önce hedefleri kontrol edin.\nMevcut dosyaların üzerine yazılmaz.', 'muted', True)
        pl.addWidget(self.notice)
        self.loading = False; self.load_profile()
        if self.load_error: self.owner.statusBar().showMessage('Profil kaydı okunamadı: ' + self.load_error)

    def current(self):
        fields = [self.fields.item(i).data(C.Qt.ItemDataRole.UserRole) for i in range(self.fields.count()) if self.fields.item(i).checkState() == C.Qt.CheckState.Checked]
        return dict(self.extras, fields=fields, separator=self.separator.currentText(),group_separator=self.group_separator.currentText(), folder=self.folder.currentText(), year_parentheses=self.year.isChecked(), include_subtitles=self.subtitles.isChecked(),sync_internal_title=self.sync_title.isChecked())

    def edit_components(self):
        self.components_dialog.exec()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'component_summary'):self.update_component_summary()

    def fit_profile_panel(self, available):
        panel=self.profile_panel;split=self.content_split
        width=max(panel.minimumSizeHint().width(), min(340,max(254,round(available*.26))))
        side_by_side=available-width-split.spacing()>=475
        split.setDirection(W.QBoxLayout.Direction.LeftToRight if side_by_side else W.QBoxLayout.Direction.TopToBottom)
        panel.setFixedWidth(width if side_by_side else available)
        split.setAlignment(panel,C.Qt.AlignmentFlag.AlignTop)
        left=available-width-split.spacing() if side_by_side else available
        padding=self.file_tools_layout.contentsMargins()
        for grid in (self.command_grid,self.file_actions):
            grid.reflow(left-padding.left()-padding.right())

    def update_component_summary(self):
        text='  ›  '.join(FIELDS[key] for key in self.current()['fields']) or 'Henüz bileşen seçilmedi'
        self.component_summary.setToolTip(text)
        self.component_summary.setText(self.component_summary.fontMetrics().elidedText(text,C.Qt.TextElideMode.ElideRight,max(100,self.component_summary.width())))

    def profile_activated(self,*_):
        if self.profile.currentData()=='create_profile':
            self.profile.setCurrentText(self._profile_name)
            self.create_profile()
        else:self.load_profile()

    def create_profile(self,name=None):
        if name is None:
            name,accepted=W.QInputDialog.getText(self,'Yeni isimlendirme profili','Profil adı:',text='Yeni profil')
            if not accepted:return False
        name=name.strip()
        if not name or len(name)>80 or any(ord(c)<32 for c in name) or name.casefold()=='yeni profil oluştur…':
            W.QMessageBox.warning(self,'Profil adı','1–80 karakter uzunluğunda bir profil adı girin.');return False
        if any(existing.casefold()==name.casefold() for existing in self.profiles):
            W.QMessageBox.warning(self,'Profil zaten var','Farklı bir ad seçin. Mevcut profil değiştirilmedi.');return False
        try:
            candidate=copy.deepcopy(self.profiles);candidate[name]=copy.deepcopy(self.current())
            save_profiles(PROFILE_FILE,candidate)
        except Exception as exc:
            W.QMessageBox.warning(self,'Profil oluşturulamadı',str(exc));return False
        self.profiles=candidate
        self.profile.insertItem(self.profile.findData('create_profile'),name)
        self.profile.setCurrentText(name);self._profile_name=name
        archive=getattr(self.owner,'archive',None)
        if archive is not None and archive.profiles.findText(name)<0:archive.profiles.addItem(name)
        self.owner.statusBar().showMessage('Yeni profil oluşturuldu: '+name,7000)
        return True

    def load_profile(self, *args):
        if self.profile.currentData()=='create_profile':self.profile.setCurrentText(self._profile_name);return
        self._profile_name=self.profile.currentText()
        p = self.profiles.get(self.profile.currentText(), DEFAULTS[self.kind.currentText()])
        if not isinstance(p,dict) or not isinstance(p.get('fields'),list) or any(k not in FIELDS for k in p['fields']) or len(p['fields'])!=len(set(p['fields'])) or p.get('separator') not in [' - ','.',' ','_'] or p.get('folder') not in FOLDERS:
            W.QMessageBox.warning(self,'Profil','Kayıtlı profil geçersiz.'); return
        self.loading = True; self.fields.clear(); self.extras = {k:v for k,v in p.items() if k not in ['fields','separator','folder','year_parentheses','include_subtitles']}
        for key in p['fields'] + [k for k in FIELDS if k not in p['fields']]:
            item = W.QListWidgetItem('  ' + FIELDS[key]); item.setData(C.Qt.ItemDataRole.UserRole,key)
            item.setFlags(item.flags() | C.Qt.ItemFlag.ItemIsUserCheckable | C.Qt.ItemFlag.ItemIsDragEnabled)
            item.setCheckState(C.Qt.CheckState.Checked if key in p['fields'] else C.Qt.CheckState.Unchecked); self.fields.addItem(item)
        self.separator.setCurrentText(p['separator']); self.group_separator.setCurrentText(p.get('group_separator','-')); self.folder.setCurrentText(p['folder'])
        self.year.setChecked(p.get('year_parentheses',False)); self.subtitles.setChecked(p.get('include_subtitles',False)); self.loading=False; self.refresh()
        self.sync_title.setChecked(p.get('sync_internal_title',False))

    def change_kind(self, *args):
        if self.loading: return
        old_kind = self.rows[0]['kind'] if self.rows else None
        if self.rows and not self.owner.confirm('İçerik türü değişsin mi?', 'Dosyalar yeniden okunacak; elle girdiğiniz bilgiler sıfırlanacak.'):
            self.loading=True; self.kind.setCurrentText(old_kind); self.loading=False; return
        paths=[r['path'] for r in self.rows]; self.rows=[]
        self.profile.setCurrentText(self.kind.currentText()); self.load_profile(); self.add_paths(paths)

    def move_field(self, delta):
        index=self.fields.currentRow(); target=index+delta
        if index<0 or not 0<=target<self.fields.count(): return
        self.loading=True; item=self.fields.takeItem(index); self.fields.insertItem(target,item); self.fields.setCurrentRow(target); self.loading=False; self.refresh()

    def add(self):
        from MedyaSecimi import choose_media
        choose_media(self.owner,'İsimlendirme')

    def add_paths(self, paths):
        known={str(r['path']).casefold() for r in self.rows}; errors=[]
        for value in paths:
            path=Path(value).resolve()
            if str(path).casefold() in known or not path.is_file() or path.suffix.lower() not in {'.mkv','.mp4','.avi','.m4v','.ts','.wmv','.mov','.webm'}: continue
            try:
                self.rows.append(dict(path=path,base=path.parent,data=__import__('IceriAktarma').name_data(path,self.kind.currentText()),kind=self.kind.currentText(),checked=True)); known.add(str(path).casefold())
            except Exception as exc: errors.append(path.name+': '+str(exc))
        self.refresh()
        if errors: W.QMessageBox.warning(self,'Eklenemeyen dosyalar','\n'.join(errors))

    def add_imported(self,paths,details,origins):
        """Keep ZIP / RAR naming in this page; publish beside the archive on approval."""
        known={str(row['path']).casefold() for row in self.rows}
        self.add_paths(paths)
        for row in self.rows:
            path=row['path']
            if str(path).casefold() in known:continue
            info=details.get(str(path),{});origin=origins.get(str(path))
            if info.get('data'):row['data'].update(info['data'])
            if info.get('error'):row['import_error']=info['error']
            if origin:
                archive=Path(origin['zip'])
                relative=Path(origin.get('relative',path.name))
                row['output_base']=Path(origin['base'])/__import__('RarArsiv').archive_stem(archive)/relative.parent
                row['zip_source']=str(archive)
        if origins:self.subtitles.setChecked(True)
        self.refresh()

    def check_changed(self, item):
        if not self.updating and item.column()==0 and item.row()<len(self.rows):
            self.rows[item.row()]['checked']=item.checkState()==C.Qt.CheckState.Checked; self.refresh()

    def show_selected_preview(self,row,*args):
        if self.updating or not 0<=row<len(self.rows):return
        selected=self.rows[row];target=selected.get('target');self.preview_text.setText(target.name if target else selected.get('error',''));self.preview_text.setToolTip(str(target or ''));self.preview_note.setText('Mevcut: '+selected['path'].name)

    def refresh(self, *args):
        if self.loading or self.updating: return
        self.updating=True
        try:
            selection=self.files.currentRow(); selected_rows=[i.row() for i in self.files.selectionModel().selectedRows()]
            scroll=self.files.verticalScrollBar().value();horizontal=self.files.horizontalScrollBar().value()
            self.files.setRowCount(len(self.rows)); profile=self.current();self.update_component_summary()
            for i,row in enumerate(self.rows):
                row['target']=None; row['error']=row.get('import_error','')
                try:
                    output=Path(row.get('output_base',row['path'].parent))/row['path'].name
                    row['target']=output.with_name(row['override_filename']) if row.get('override_filename') else target_for(output,row['data'],dict(profile,folder='Klasörleme yok'),row['kind'])
                except Exception as exc: row['error']=str(exc)
            jobs=[(r['path'],r['target']) for r in self.rows if r['checked'] and r['target'] is not None]
            self.problems=validate(jobs)
            for i,row in enumerate(self.rows):
                checkbox=W.QTableWidgetItem(); checkbox.setFlags(C.Qt.ItemFlag.ItemIsEnabled | C.Qt.ItemFlag.ItemIsUserCheckable | C.Qt.ItemFlag.ItemIsSelectable)
                checkbox.setCheckState(C.Qt.CheckState.Checked if row['checked'] else C.Qt.CheckState.Unchecked); self.files.setItem(i,0,checkbox)
                state=row['error'] or ('Zaten aynı' if row['path']==row['target'] else 'Klasik biçim · hazır' if row.get('override_filename') else 'Hazır')
                if not row['error'] and 'group' in profile['fields'] and not row['data'].get('group'):
                    state='Yayıncı eksik'
                if row['target'] and any(str(row['target']) in error for error in self.problems): state='Çakışma'
                for col,text in [(1,row['path'].name),(2,row['target'].name if row['target'] else 'Bilgileri tamamlayın'),(3,state)]:
                    item=W.QTableWidgetItem(text); item.setToolTip(str(row['path']) if col==1 else str(row['target']) if col==2 and row['target'] else text); self.files.setItem(i,col,item)
                    if col==3: item.setForeground(G.QColor('#c5772e' if state not in ['Hazır','Zaten aynı'] else '#009f97'))
            self.files.clearSelection()
            for index in selected_rows:
                if index<len(self.rows):self.files.selectionModel().select(self.files.model().index(index,0),C.QItemSelectionModel.SelectionFlag.Select|C.QItemSelectionModel.SelectionFlag.Rows)
            checked_rows=[i for i,r in enumerate(self.rows) if r['checked']]
            if checked_rows and (not 0<=selection<len(self.rows) or not self.rows[selection]['checked']):
                selection=checked_rows[0]
                if not any(i in checked_rows for i in selected_rows):self.files.selectRow(selection)
            if 0<=selection<len(self.rows):self.files.selectionModel().setCurrentIndex(self.files.model().index(selection,1),C.QItemSelectionModel.SelectionFlag.NoUpdate)
            self.files.verticalScrollBar().setValue(scroll);self.files.horizontalScrollBar().setValue(horizontal)
            self.count.setText(f'{len(self.rows)} dosya · {len(checked_rows)} işaretli'); self.empty.setVisible(not self.rows)
            if self.rows:
                chosen=self.rows[max(0,min(selection,len(self.rows)-1))]
                self.preview_text.setText(chosen['target'].name if chosen['target'] else chosen['error']);self.preview_text.setToolTip(str(chosen['target'] or '')); self.preview_note.setText('Mevcut: '+chosen['path'].name)
            else:
                demo=metadata(Path('Breaking.Bad.S01E01.Pilot.1080p.10bit.WEBRip.x265.mkv'),'Dizi')
                demo.update(start_year='2008',end_year='2013',season_first='2008',season_last='2008',year='2008',audio='AAC',channels='5.1',language='TR')
                try: text=target_for(Path('video.mkv'),demo,dict(profile,folder='Klasörleme yok'),self.kind.currentText()).name
                except Exception as exc: text=str(exc)
                self.preview_text.setText(text); self.preview_note.setText('Örnek dosya · dosya eklediğinizde gerçek hedef gösterilir')
            self.notice.setText(self.problems[0] if self.problems else 'Önce hedefleri kontrol edin.\nMevcut dosyaların üzerine yazılmaz.')
        finally: self.updating=False

    def edit_selected(self):
        from ModernModuller import checked_index
        index=checked_index(self)
        if index is not None:self.edit_row(index,bulk=True)

    def edit_row(self,index,bulk=False):
        if not 0<=index<len(self.rows): return
        row=self.rows[index]; targets=[r for r in self.rows if r['checked']] if bulk else [row]; original=dict(row['data']); dialog=W.QDialog(self); dialog.setWindowTitle('Dosya bilgilerini doğrulayın'); dialog.resize(850,660)
        outer=W.QVBoxLayout(dialog); outer.setContentsMargins(26,26,26,26); outer.addWidget(label(f'{len(targets)} işaretli dosyanın bilgilerini düzenleyin' if bulk else row['path'].name,'section',True))
        scroll=W.QScrollArea(); scroll.setWidgetResizable(True); body=W.QWidget(); grid=W.QGridLayout(body); grid.setSpacing(14); controls={}
        for i,key in enumerate(META):
            col=(i%2)*2; line=i//2; grid.addWidget(label(LABELS[key],'muted'),line,col)
            control=W.QLineEdit(row['data'].get(key,'')); controls[key]=control; grid.addWidget(control,line,col+1)
        scroll.setWidget(body); outer.addWidget(scroll,1)
        outer.addWidget(label('Yalnız değiştirdiğiniz alanlar tüm işaretli dosyalara uygulanır. Değişmeyen bölüm numaraları ve diğer bilgiler korunur.' if bulk else 'Eksik teknik bilgi ve yayın yılı tahmin edilmez. Değerleri doğrulayarak girin.','muted',True))
        def commit():
            changes={k:v.text().strip() for k,v in controls.items() if v.text().strip()!=str(original.get(k,''))}
            for target in targets:
                target['data'].update(changes)
                if changes:
                    target.pop('override_filename',None);target.pop('import_error',None)
            dialog.accept(); self.refresh()
        outer.addWidget(button('Bilgileri uygula',commit,'primary')); dialog.exec()

    def remove(self):
        self.rows=[r for r in self.rows if not r['checked']]; self.refresh()

    def template_settings(self):
        dialog=W.QDialog(self);dialog.setWindowTitle('Klasör düzeni')
        layout=W.QVBoxLayout(dialog);layout.setContentsMargins(26,26,26,26);layout.setSpacing(14)
        from KlasorSablonlari import template_controls
        controls=template_controls(layout,self.extras)
        def commit():
            self.extras.update({k:v.text().strip() for k,v in controls.items()});self.folder.setCurrentText('Özel şablon');dialog.accept();self.refresh()
        layout.addWidget(button('Klasör düzenini uygula',commit,'primary'));dialog.exec()
    def save_profile(self):
        name=self.profile.currentText().strip()
        if not name: return
        if name in self.profiles and not self.owner.confirm('Profil güncellensin mi?',name): return
        try:
            candidate=dict(self.profiles); candidate[name]=self.current(); save_profiles(PROFILE_FILE,candidate); self.profiles=candidate
            if self.profile.findText(name)<0: self.profile.addItem(name)
            self.owner.statusBar().showMessage('Profil kaydedildi: '+name,8000)
        except Exception as exc: W.QMessageBox.warning(self,'Profil kaydedilemedi',str(exc))

    def jobs(self):
        self.refresh(); selected=[r for r in self.rows if r['checked']]
        if any(r['error'] for r in selected): raise ValueError('Seçili dosyaların eksik bilgilerini tamamlayın.')
        jobs=[(r['path'],r['target']) for r in selected]
        if self.subtitles.isChecked(): jobs+=companion_jobs(jobs)
        return selected,jobs

    def subtitle_preview(self):
        try:
            _,jobs=self.jobs(); subs=companion_jobs([(r['path'],r['target']) for r in self.rows if r['checked'] and r['target']])
            self.owner.show_plan('Eş altyazı önizlemesi',subs,False)
        except Exception as exc: W.QMessageBox.warning(self,'Önizleme',str(exc))

    def apply(self):
        try:
            selected,jobs=self.jobs(); errors=validate(jobs)
            if errors: raise ValueError('\n'.join(errors))
            changed=[(s,t) for s,t in jobs if s!=t]
            if not changed: self.owner.statusBar().showMessage('Uygulanacak değişiklik yok.',6000); return
            if not self.owner.show_plan('Son kontrol · '+str(len(changed))+' dosya',jobs,True): return
            # Revalidate after the user has reviewed the exact complete plan.
            completed_ids={id(r) for r in selected if r['path']!=r['target']}
            def done(result):
                moved=result['moved'];moved_targets={str(t) for _,t in moved}
                self.rows=[r for r in self.rows if not (id(r) in completed_ids and str(r['path']) in moved_targets)]
                self.refresh()
                if self.sync_title.isChecked() and moved:
                    paths=[t for _,t in moved if t.suffix.lower()=='.mkv']
                    def work(cancel,progress):
                        from IcBaslik import esitle
                        results=[]
                        for path in paths:
                            if cancel.is_set():break
                            progress('İç başlık: '+path.name);results.append(path.name+': '+esitle(path,log_enabled=self.owner.preferences['mkv_log']))
                        return results
                    self.owner.run_task(work,lambda results:W.QMessageBox.information(self,'İç başlık sonuçları','\n'.join(results)))
            self.owner.run_file_jobs(jobs,done)
        except Exception as exc: W.QMessageBox.warning(self,'İşlem durduruldu',str(exc))

class StudioPage(W.QWidget):
    def __init__(self,owner,column=False):
        super().__init__(); self.owner=owner; self.path=None; self.cues=[]; self.history=[]; self.future=[]; self.saved_raw=None; self.saved_cues=[]; self.active_row=-1
        outer=W.QVBoxLayout(self); outer.setContentsMargins(0,0,0,0); outer.setSpacing(14)
        head=W.QHBoxLayout(); titles=W.QVBoxLayout(); titles.addWidget(label('Altyazı Stüdyosu','title')); titles.addWidget(label('Satırları düzenleyin ve önizleyin.','muted')); head.addLayout(titles,1)
        if not column:outer.addLayout(head)
        self.inputs=[]
        queue=W.QHBoxLayout();queue.setSpacing(8)
        self.add_subtitle_button=button('Altyazı ekle',self.add_inputs,tooltip='SRT dosyası, birden fazla altyazı, klasör veya ZIP / RAR arşivi ekleyin.')
        queue.addWidget(self.add_subtitle_button);queue.addWidget(label('Altyazılar','muted'))
        self.input_toolbar=queue
        self.input_list=W.QComboBox();self.input_list.setMinimumWidth(140);self.input_list.setMinimumContentsLength(18)
        self.input_list.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.input_list.setPlaceholderText('Henüz altyazı eklenmedi');self.input_list.setAccessibleName('Eklenen altyazılar')
        self.input_list.currentIndexChanged.connect(self.select_input);queue.addWidget(self.input_list,1)
        self.remove_input_button=button('Listeden çıkar',self.remove_input,tooltip='Yalnızca çalışma listesinden kaldırır; altyazı dosyasını silmez.')
        queue.addWidget(self.remove_input_button)
        from AltyaziKodlama import open_dialog as open_encoding
        self.encoding_button=button('Kodlama',lambda:open_encoding(self),tooltip='UTF-8 veya Windows Türkçe kodlamasında ayrı altyazı kopyası oluşturun; özgün dosya korunur.')
        self.encoding_button.setAccessibleName('Altyazı kodlamasını dönüştür')
        queue.addWidget(self.encoding_button);outer.addLayout(queue)
        self.input_list.model().rowsInserted.connect(self.refresh_input_controls)
        self.input_list.model().rowsRemoved.connect(self.refresh_input_controls)
        self.refresh_input_controls()
        self.video_panel=None;self.preview_split=W.QSplitter(C.Qt.Orientation.Horizontal);self.preview_split.setChildrenCollapsible(False)
        box,bl=card();self.editor_layout=bl
        # The widget must grow to its controls' true minimum at high DPI;
        # the existing workspace QScrollArea then scrolls vertically.
        bl.setSizeConstraint(W.QLayout.SizeConstraint.SetMinimumSize)
        # The review panel can consume available height; never compress the SRT
        # editor until form controls overlap.
        # Reserve real space for the table and controls. The outer workspace is
        # scrollable, so on short screens it scrolls instead of overlapping.
        box.setMinimumHeight(900)
        self.preview_split.addWidget(box);self.preview_split.setMinimumHeight(920)
        outer.addWidget(self.preview_split,1)
        self.filename=label('Bir altyazı dosyası seçin','section');self.filename.setParent(self);self.filename.hide()
        self.stats=label('0 satır','eyebrow')
        self.lines=table(['SATIR','BAŞLANGIÇ','BİTİŞ','METİN']); self.lines.horizontalHeader().setSectionResizeMode(3,W.QHeaderView.ResizeMode.Stretch); self.lines.setColumnWidth(0,64); self.lines.setColumnWidth(1,150); self.lines.setColumnWidth(2,150);  self.lines.setMinimumHeight(300); self.lines.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows); self.lines.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection); self.lines.currentCellChanged.connect(self.select); bl.addWidget(self.lines,3)
        timebar=W.QHBoxLayout(); self.start=W.QLineEdit(); self.end=W.QLineEdit(); self.start.setPlaceholderText('00:00:00,000'); self.end.setPlaceholderText('00:00:00,000')
        timebar.addWidget(label('Başlangıç','muted')); timebar.addWidget(self.start); timebar.addSpacing(15); timebar.addWidget(label('Bitiş','muted')); timebar.addWidget(self.end); self.cps=label('— karakter/sn','eyebrow'); timebar.addWidget(self.cps); bl.addLayout(timebar)
        self.text=W.QTextEdit(); self.text.setPlaceholderText('Bir altyazı satırı seçtiğinizde metin burada görünür.'); self.text.setMinimumHeight(55); self.text.setMaximumHeight(90); bl.addWidget(self.text,0)
        from AltyaziBicimIslemleri import ACTION_GROUPS
        tools = W.QHBoxLayout()
        tools.addWidget(label('Metin işlemi','muted'))
        from CompactFormatMenu import CompactFormatPicker
        self.format_action = CompactFormatPicker(self)
        self.format_action.addItem('Metin işlemi seçin')
        self.format_action.model().item(0).setEnabled(False)
        for group, actions in ACTION_GROUPS.items():
            self.format_action.addItem(group)
            heading=self.format_action.model().item(self.format_action.count()-1)
            heading.setEnabled(False);heading.setSelectable(False)
            font=heading.font();font.setBold(True);heading.setFont(font)
            heading.setForeground(G.QColor('#647b8c'))
            for action in actions:self.format_action.addItem(action,'action')
        self.format_action.setMaxVisibleItems(20)
        self.format_action.activated.connect(self.apply_format)
        tools.addWidget(self.format_action,2)
        from ScopeCombo import ScopeCombo
        self.format_scope = ScopeCombo()
        self.format_scope.addItems(['Seçili tablo satırları','Seçili metin','Satırın tamamı','İmleç konumu','Metnin başı','Metnin sonu'])
        self.format_scope.setToolTip('Uygulama yeri: seçili metin, satır, imleç veya metnin başı/sonu. Seçili kapsam korunur.')
        self.lines.cellClicked.connect(self.format_table_selection)
        self.text.selectionChanged.connect(self.format_text_selection)
        tools.addWidget(self.format_scope,1)
        self.format_action.setToolTip('Menüden seçtiğiniz işlem seçili kapsama hemen uygulanır. Geri al ile geri dönebilirsiniz.')
        bl.addLayout(tools)
        from AssDisAktarim import install_ass_controls
        self.ass_controls=install_ass_controls(self,bl)
        # A compact two-row editor avoids clipping on narrow/DPI-scaled windows.
        recapbar=W.QGridLayout();recapbar.setHorizontalSpacing(10);recapbar.setVerticalSpacing(8)
        from AltyaziOncekiBolumKalibi import TEMPLATES
        self.recap_template=combo(list(TEMPLATES))
        self.recap_template.setEditable(True)
        self.recap_template.setToolTip('Önceki bölüm ifadesi; dizi adı ve ek otomatik hesaplanır.')
        self.recap_auto=W.QCheckBox('Dizi adını SRT dosyasından otomatik al')
        self.recap_auto.setChecked(True)
        self.recap_auto.setToolTip('Dosya adından diziyi çıkarır, Türkçe ekleri otomatik üretir. Sonuç uygulanmadan önce düzenlenebilir.')
        recapbar.addWidget(label('Önceki bölüm ifadesi','muted'),0,0)
        recapbar.addWidget(self.recap_template,0,1,1,3)
        recapbar.addWidget(self.recap_auto,1,0,1,2)
        recapbar.addWidget(button('Bu satıra uygula',self.apply_recap_current),1,2)
        recapbar.addWidget(button('Ekli bölümlerde eşleştir',self.apply_recap_episodes),1,3)
        recapbar.setColumnStretch(1,2)
        bl.addLayout(recapbar)
        insertbar=W.QHBoxLayout()
        insertbar.addWidget(button('↑ Önüne boş satır',lambda:self.insert_blank(-1)))
        insertbar.addWidget(button('↓ Sonrasına boş satır',lambda:self.insert_blank(1)))
        insertbar.addWidget(label('Boş satır, metin ve zaman girilince kaydedilir.','muted'))
        insertbar.addStretch()
        bl.addLayout(insertbar)
        self.save_button=button('Dosyayı kaydet',self.save,'primary',tooltip='Açık SRT dosyasındaki düzenlemeleri kaydeder. Dosya dışarıdan değişmişse üzerine yazmaz.');editbar=ActionGrid([button('Satırı güncelle',self.commit,'primary'),button('Geri al',self.undo),button('Yinele',self.redo),button('Yazım ve onarımı aç / kapat',self.open_review),button('SRT olarak kaydet',self.export_srt),self.save_button]);bl.addLayout(editbar)
        bottom=W.QHBoxLayout(); bottom.addWidget(button('Hata analizi',self.analyze)); self.shift=W.QSpinBox(); self.shift.setButtonSymbols(W.QAbstractSpinBox.ButtonSymbols.NoButtons); self.shift.setRange(-3600000,3600000); self.shift.setSuffix(' ms'); self.shift.setSingleStep(100); self.shift.setToolTip('Negatif: daha erken, pozitif: daha geç'); bottom.addWidget(self.shift); bottom.addWidget(button('Zamanı kaydır',self.shift_time)); bottom.addStretch();bottom.addWidget(self.stats); bl.insertLayout(0,bottom)

        self.install_video_panel()
        from StudioYerlesimi import install as install_workbench
        install_workbench(self,box,recapbar)
        self.lines.cellClicked.connect(self.seek_selected_row)

    def seek_selected_row(self,row,column):
        if row==self.active_row and self.video_panel is not None and self.video_panel.path:
            self.video_panel.jump_to_cue()

    def install_video_panel(self):
        if self.video_panel is None:
            from VideoOnizleme import VideoPanel
            self.video_panel=VideoPanel(self)
            # The preview action belongs beside 'Altyazı ekle', not in a second video toolbar.
            self.input_toolbar.insertWidget(1,self.video_panel.open_button)
            outer=self.layout();outer.insertWidget(outer.indexOf(self.preview_split),self.video_panel)
        return self.video_panel

    def open_video_path(self,path,inspect_embedded=True):
        panel=self.install_video_panel()
        panel.load_path(Path(path))
        panel.scan_embedded(auto_open=inspect_embedded)

    def refresh_video_preview(self):
        if self.video_panel is not None:self.video_panel.preview_current_cue()

    def format_table_selection(self, *_):
        cursor=self.text.textCursor();cursor.clearSelection();self.text.setTextCursor(cursor)
        self.format_scope.setCurrentText('Seçili tablo satırları')

    def format_text_selection(self):
        if self.text.textCursor().hasSelection():
            self.format_scope.setCurrentText('Seçili metin')

    def apply_format(self):
        from AltyaziBicimIslemleri import transform as base_transform, format_color, is_position_action, SYMBOLS, cursor_offset
        if self.active_row<0 or not self.cues:return
        if self.format_action.currentData()!='action':return
        action=self.format_action.currentText()
        color=self.format_action.color_options()
        def transform(value,operation,start=0,end=None):
            return format_color(value,start=start,end=end,**color) if color else base_transform(value,operation,start,end)
        scope=self.format_scope.currentText()
        text=self.text.toPlainText()
        cursor=self.text.textCursor()
        if action in SYMBOLS:
            if scope=='Metnin başı':start=end=0
            elif scope=='Metnin sonu':start=end=len(text)
            else:start,end=cursor_offset(text,cursor.selectionStart()),cursor_offset(text,cursor.selectionEnd())
            scope='Simge ekleme'
        elif is_position_action(action) and scope!='Seçili tablo satırları': start,end=0,len(text)
        elif scope=='Seçili metin':
            if not cursor.hasSelection():
                W.QMessageBox.information(self,'Metin seçimi','Önce düzenleme alanındaki metni seçin.');return
            start,end=cursor_offset(text,cursor.selectionStart()),cursor_offset(text,cursor.selectionEnd())
        elif scope=='İmleç konumu': start=end=cursor_offset(text,cursor.position())
        elif scope=='Metnin başı': start=end=0
        elif scope=='Metnin sonu': start=end=len(text)
        else: start,end=0,len(text)
        if scope=='Seçili tablo satırları':
            rows=sorted({idx.row() for idx in self.lines.selectionModel().selectedRows()})
            if not self.commit():return
            if not rows:rows=[self.active_row]
            before=copy.deepcopy(self.cues)
            try:
                for row in rows:
                    before[row]['text']=transform(before[row]['text'],action)
                self.snapshot();self.cues=before;self.render()
                self.lines.clearSelection()
                for row in rows:
                    self.lines.selectionModel().select(self.lines.model().index(row,0), C.QItemSelectionModel.SelectionFlag.Select | C.QItemSelectionModel.SelectionFlag.Rows)
                self.autosave();self.refresh_video_preview()
            except Exception as exc:W.QMessageBox.warning(self,'İşlem uygulanamadı',str(exc))
            return
        try:
            result=transform(text,action,start,end)
            self.text.setPlainText(result)
            if not self.commit():return
            self.refresh_video_preview()
            self.owner.statusBar().showMessage(action+' uygulandı ve kaydedildi.',5000)
        except Exception as exc:W.QMessageBox.warning(self,'İşlem uygulanamadı',str(exc))

    def apply_recap_current(self):
        if self.active_row<0:return
        replacement=self.recap_template.currentText().strip()
        if self.recap_auto.isChecked():
            try:
                from AltyaziOncekiBolumKalibi import recap_caption
                from AltyaziOncekiBolum import existing_template
                choice=self.recap_template.currentText()
                if choice=='Otomatik (mevcut ifadeyi koru)':
                    choice=existing_template(self.text.toPlainText())
                replacement=recap_caption(self.path,locative=None,genitive=None,template=choice)
                self.recap_template.setToolTip(replacement)
            except ValueError as error:
                W.QMessageBox.information(self,'Dizi eki',str(error));return
        if not replacement or '\\n' in replacement or '-->' in replacement:
            W.QMessageBox.warning(self,'Önceki bölüm kalıbı','Geçerli tek satırlık metin girin.');return
        if self.recap_auto.isChecked() and not self.owner.confirm(
                'Otomatik ek önizlemesi',
                f'Önerilen metin:\\n\\n{replacement}\\n\\n'
                'Yabancı dizi adlarında telaffuz yazılıştan farklı olabilir. '
                'Eki kontrol edip uygula?'):
            return
        self.text.setPlainText(replacement)
        self.commit()

    def apply_recap_episodes(self):
        from AltyaziOncekiBolum import planned_changes,apply_plan
        replacement=self.recap_template.currentText().strip()
        paths=[p for p in self.inputs if p.suffix.lower()=='.srt']
        if not paths:return
        if not self.commit():return
        try:
            changes=planned_changes(paths,replacement,auto_title=self.recap_auto.isChecked(),template=self.recap_template.currentText(),locative=None,genitive=None)
            count=sum(len(hits) for _,_,_,hits in changes)
            if not count:
                self.owner.statusBar().showMessage('İlk üç dakikada tanınan önceki bölüm kalıbı bulunamadı.',8000);return
            details='\\n'.join(f'{p.name}: '+', '.join(f'{row+1}. satır → {new}' for row,_,new in hits) for p,_,_,hits in changes)
            if not self.owner.confirm('Ekli bölümlerde standartlaştır',
                    f'{len(changes)} dosyada {count} eşleşen altyazı değişecek.\\n\\n{details}\\n\\n'
                    'Otomatik ekleri kontrol edin: yabancı adların telaffuzu farklı olabilir.\\n'
                    'Yalnız tanınan giriş satırları değişir. Kaynak SRT üzerine kaydedilir. Devam?'):
                return
            apply_plan(changes)
            if self.path in [p for p,_,_,_ in changes]:
                self.load_path(self.path)
            self.owner.statusBar().showMessage(f'{count} önceki bölüm satırı {len(changes)} SRT dosyasında standartlaştırıldı.',10000)
        except Exception as exc:
            W.QMessageBox.warning(self,'Toplu standartlaştırma yapılamadı',str(exc))

    def insert_blank(self,direction):
        if self.active_row<0 or not self.commit():return
        row=self.active_row
        if direction<0:
            left=self.cues[row-1]['end'] if row else 0
            right=self.cues[row]['start']
            insertion=row
        else:
            left=self.cues[row]['end']
            right=self.cues[row+1]['start'] if row+1<len(self.cues) else left+2000
            insertion=row+1
        if right-left<200:
            W.QMessageBox.warning(self,'Boş satır eklenemedi','Bu konumda boş zaman aralığı yok. Önce komşu altyazıların zamanlarını düzenleyin.');return
        start=left+min(100,(right-left)//4)
        end=min(right,start+max(100,(right-start)//2))
        if end<=start:
            W.QMessageBox.warning(self,'Boş satır eklenemedi','Zaman aralığı çok dar.');return
        self.snapshot()
        self.cues.insert(insertion,dict(start=start,end=end,text=''))
        self.lines.blockSignals(True)
        self.render()
        self.lines.setCurrentCell(insertion,3)
        self.lines.blockSignals(False)
        self.load_editor(insertion)
        self.text.setFocus()
        self.owner.statusBar().showMessage('Boş satıra metin girin, ardından Satırı güncelle. Boş SRT bloğu kaydedilemez.',9000)

    def autosave(self):
        if not self.path:return False
        if any(not cue['text'].strip() for cue in self.cues):
            return False
        from AltyaziMotoru import save_srt_in_place
        try:
            self.saved_raw=save_srt_in_place(self.path,self.saved_raw,self.cues)
            self.saved_cues=copy.deepcopy(self.cues)
            return True
        except Exception as exc:
            W.QMessageBox.warning(self,'Kaynak SRT kaydedilemedi',
                                  str(exc)+'\\nDüzenlemeler bellekte tutuluyor. Kaynak dosyayı kapatmayın.')
            return False

    def open_review(self):
        if hasattr(self,'column_workspace'):self.owner.open_review(self)
        else:self.owner.open_review()

    def refresh_input_controls(self,*_):
        populated=self.input_list.count()>0
        self.input_list.setEnabled(populated);self.remove_input_button.setEnabled(populated)

    def add_inputs(self):
        from MedyaSecimi import choose_media
        if hasattr(self,'column_workspace'):choose_media(self.owner,'Altyazı Stüdyosu',studio_page=self)
        else:choose_media(self.owner,'Altyazı Stüdyosu')

    def add_paths(self,paths):
        from IceriAktarma import SUB
        known={str(p).casefold() for p in self.inputs}
        known|={str(Path(info['source']).resolve()).casefold() for cache,info in getattr(self,'_sub_origins',{}).items() if cache.casefold() in known}
        self.input_list.blockSignals(True)
        for path in map(Path,paths):
            path=path.resolve()
            if path.suffix.lower() not in SUB or str(path).casefold() in known:continue
            known.add(str(path).casefold());self.inputs.append(path);self.input_list.addItem(path.name,str(path));self.input_list.setItemData(self.input_list.count()-1,str(path),C.Qt.ItemDataRole.ToolTipRole)
        self.input_list.blockSignals(False)
        if self.path is None and self.inputs:self.select_input(0)
        if hasattr(self,'column_workspace'):self.column_workspace.editor_loaded(self,allow_auto=True)

    def remove_input(self):
        index=self.input_list.currentIndex()
        if not 0<=index<len(self.inputs):return
        target=self.inputs[index]
        if self.path==target and self.is_dirty():
            if not self.owner.confirm('Altyazı listeden kaldırılsın mı?',
                    'Kaydedilmemiş düzenlemeler bırakılacak. SRT dosyası bilgisayarınızda kalacak.'):
                return
        self.input_list.blockSignals(True)
        try:
            self.inputs.pop(index)
            self.input_list.removeItem(index)
            if self.path==target:
                self.path=None
                self.saved_raw=None
                self.saved_cues=[]
                self.cues=[]
                self.history=[]
                self.future=[]
                self.active_row=-1
                self.lines.blockSignals(True)
                self.lines.setRowCount(0)
                self.lines.blockSignals(False)
                self.start.clear()
                self.end.clear()
                self.text.clear()
                self.cps.setText('— karakter/sn')
                self.filename.setText('Bir altyazı dosyası seçin')
                self.stats.setText('0 satır')
        finally:
            self.input_list.blockSignals(False)
        if self.path is None and self.inputs:
            self.select_input(min(index,len(self.inputs)-1))
        if hasattr(self,'column_workspace'):self.column_workspace.editor_loaded(self)
        self.owner.statusBar().showMessage(
            target.name+' çalışma listesinden kaldırıldı. Kaynak dosya silinmedi.',7000)

    def select_input(self,index):
        if not 0<=index<len(self.inputs):return
        path=self.inputs[index]
        previous=next((i for i,p in enumerate(self.inputs) if p==self.path),-1)
        if path==self.path:return
        if self.is_dirty() and not self.owner.confirm('Başka altyazı açılsın mı?','Kaydedilmemiş düzenlemeler bırakılacak.'):
            self.input_list.blockSignals(True);self.input_list.setCurrentIndex(previous);self.input_list.blockSignals(False);return
        try:
            if path.suffix.lower() not in ('.srt','.sub'):raise ValueError('SRT ve metin SUB düzenlenebilir. ASS/SSA/VTT/IDX için eşleştirme sekmesini kullanın.')
            if self.load_path(path) is False:
                self.input_list.blockSignals(True);self.input_list.setCurrentIndex(previous);self.input_list.blockSignals(False)
        except Exception as exc:
            self.input_list.blockSignals(True);self.input_list.setCurrentIndex(previous);self.input_list.blockSignals(False)
            W.QMessageBox.warning(self,'Altyazı açılamadı',str(exc))

    def open_video_preview(self):
        self.install_video_panel().open_related_video()

    def open(self):
        if self.is_dirty() and not self.owner.confirm('Başka dosya açılsın mı?','Kaydedilmemiş düzenlemeler ve editördeki metin bırakılacak.'): return
        name,_=W.QFileDialog.getOpenFileName(self,'SRT dosyası','','Altyazı (*.srt)')
        if name:
            try: self.load_path(Path(name))
            except Exception as exc: W.QMessageBox.warning(self,'SRT açılamadı',str(exc))

    def load_sub(self,path):
        from SubMetin import working_copy,FPSRequired,matching_video_fps,VideoFPSUnclear
        from Yollar import ANA_KLASOR
        force_prompt=False
        try:automatic=matching_video_fps(path,getattr(self.video_panel,'path',None))
        except VideoFPSUnclear:automatic=None;force_prompt=True
        try:
            if force_prompt:raise FPSRequired('Video FPS bilgisi belirsiz.')
            cache,converted,info=working_copy(path,ANA_KLASOR/'AltyaziCalismaKopyalari',automatic[0] if automatic else None)
        except FPSRequired:
            items=['24000/1001','24','25','30000/1001','30','50','60000/1001','60']
            value,accepted=W.QInputDialog.getItem(self,'SUB zamanlaması için FPS','Kare tabanlı SUB için videonun FPS değerini seçin:',items,2,True)
            if not accepted:return False
            cache,converted,info=working_copy(path,ANA_KLASOR/'AltyaziCalismaKopyalari',value)
        if automatic:info['fps_source']='video';info['video']=str(automatic[1])
        elif info.get('fps'):info['fps_source']='SUB başlığı / kullanıcı seçimi'
        if not hasattr(self,'_sub_caches'):
            self._sub_caches=[]
            self.destroyed.connect(lambda *_,caches=self._sub_caches:[item.cleanup() for item in caches])
        self._sub_caches.append(cache)
        if not hasattr(self,'_sub_origins'):self._sub_origins={}
        self._sub_origins[str(converted.resolve())]=info
        # Replace the original import-list row with its editable working copy.
        matches=[i for i,item in enumerate(self.inputs) if item.resolve()==Path(path).resolve()]
        self.input_list.blockSignals(True)
        for index in reversed(matches):self.inputs.pop(index);self.input_list.removeItem(index)
        self.input_list.blockSignals(False)
        self.load_path(converted)
        index=self.inputs.index(converted.resolve());self.input_list.setItemText(index,Path(path).name+' → SRT')
        self.input_list.setItemData(index,str(Path(path).resolve())+' · '+info['format']+'; özgün SUB korunur.',C.Qt.ItemDataRole.ToolTipRole)
        self.owner.statusBar().showMessage('Metin SUB, SRT çalışma kopyasında açıldı. '+(info['fps']+' FPS videodan alındı. ' if automatic else '')+'SRT olarak kaydet ile ayrı dosya oluşturabilirsiniz.',10000)
        return True

    def export_srt(self):
        if not self.path or not self.cues:return
        from SubMetin import srt_bytes
        from GuvenliDosya import exclusive_write
        try:
            cues=copy.deepcopy(self.cues)
            if 0<=self.active_row<len(cues):cues[self.active_row]=self.editor_value()
            content=srt_bytes(cues)
            source=Path(self.sub_origin['source']) if getattr(self,'sub_origin',None) else self.path
            suggested=source.with_suffix('.srt') if getattr(self,'sub_origin',None) else source.with_name(source.stem+'.duzenlenmis.srt')
            name,_=W.QFileDialog.getSaveFileName(self,'SRT olarak kaydet',str(suggested),'SRT altyazısı (*.srt)')
            if not name:return
            target=Path(name)
            if target.suffix.lower()!='.srt':target=Path(str(target)+'.srt')
            if hasattr(self,'column_workspace'):self.column_workspace.check_path(self,target)
            exclusive_write(target,content)
            if getattr(self,'sub_origin',None) or getattr(self,'embedded_origin',None):
                old_path=self.path
                if cues!=self.cues:self.snapshot()
                self.cues=cues;self.path=target.resolve();self.saved_raw=content;self.saved_cues=copy.deepcopy(cues)
                index=self.inputs.index(old_path) if old_path in self.inputs else -1
                if index>=0:
                    self.inputs[index]=self.path;self.input_list.setItemText(index,self.path.name);self.input_list.setItemData(index,str(self.path));self.input_list.setItemData(index,str(self.path),C.Qt.ItemDataRole.ToolTipRole)
                self.sub_origin=None;self.embedded_origin=None;self.filename.setText(self.path.name);self.render()
                if self.video_panel is not None:self.video_panel.export_copy_button.hide()
                if hasattr(self,'column_workspace'):self.column_workspace.editor_loaded(self)
            self.owner.statusBar().showMessage('SRT dosyası oluşturuldu: '+str(target),7000)
            return target
        except Exception as error:W.QMessageBox.warning(self,'SRT kaydedilemedi',str(error))

    def load_path(self,path):
        path=Path(path)
        if path.suffix.lower()=='.sub':return self.load_sub(path)
        if hasattr(self,'column_workspace'):self.column_workspace.check_path(self,path)
        from AltyaziMotoru import read_srt
        raw,cues=read_srt(path)
        self.embedded_origin=getattr(self,'_embedded_origins',{}).get(str(Path(path).resolve()))
        self.sub_origin=getattr(self,'_sub_origins',{}).get(str(Path(path).resolve()))
        path=Path(path).resolve()
        if path not in self.inputs:
            self.input_list.blockSignals(True);self.inputs.append(path);self.input_list.addItem(path.name,str(path));self.input_list.blockSignals(False)
        self.input_list.blockSignals(True);self.input_list.setCurrentIndex(self.inputs.index(path));self.input_list.blockSignals(False)
        self.path=path; self.saved_raw=raw; self.cues=cues; self.history=[]; self.future=[]; self.saved_cues=copy.deepcopy(cues); self.active_row=-1; self.filename.setText(path.name); self.render()
        if hasattr(self,'column_workspace'):self.column_workspace.editor_loaded(self)
        if self.recap_auto.isChecked():
            from AltyaziOncekiBolumKalibi import recap_caption
            try:self.recap_template.setToolTip(recap_caption(path,locative=None,genitive=None,template=self.recap_template.currentText()))
            except ValueError:pass

    def render(self):
        from AltyaziMotoru import stamp, issues
        index=max(0,self.lines.currentRow()); self.lines.blockSignals(True); self.lines.setRowCount(len(self.cues)); found=issues(self.cues)
        for i,cue in enumerate(self.cues):
            warning=' · '.join(found.get(i,[]))
            for j,value in enumerate([str(i+1),stamp(cue['start']),stamp(cue['end']),cue['text'].replace('\n',' / ')]):
                item=W.QTableWidgetItem(value)
                item.setToolTip(value+('\nUyarı: '+warning if warning else ''))
                if warning:
                    item.setData(C.Qt.ItemDataRole.AccessibleDescriptionRole,warning)
                    if j==0:item.setIcon(self.style().standardIcon(W.QStyle.StandardPixmap.SP_MessageBoxWarning))
                self.lines.setItem(i,j,item)
        self.stats.setText(f'{len(self.cues)} satır · {len(found)} uyarılı satır')
        if self.cues:
            index=min(index,len(self.cues)-1); self.lines.setCurrentCell(index,3); self.load_editor(index)
        self.lines.blockSignals(False)

    def select(self,row,*args):
        if row==self.active_row or not 0<=row<len(self.cues):return
        if self.editor_dirty():
            reply=W.QMessageBox.question(self,'Satırda kaydedilmemiş düzenleme','Evet: satırı güncelle. Hayır: bu düzenlemeden vazgeç. İptal: düzenlemeye devam et.',W.QMessageBox.StandardButton.Yes|W.QMessageBox.StandardButton.No|W.QMessageBox.StandardButton.Cancel,W.QMessageBox.StandardButton.Cancel)
            if reply==W.QMessageBox.StandardButton.Yes:
                if self.commit():return
                reply=W.QMessageBox.StandardButton.Cancel
            if reply==W.QMessageBox.StandardButton.Cancel:
                self.lines.blockSignals(True);self.lines.setCurrentCell(self.active_row,3);self.lines.blockSignals(False);return
        self.load_editor(row)

    def load_editor(self,row):
        from AltyaziMotoru import stamp, cps
        if not 0<=row<len(self.cues): return
        self.active_row=row
        cue=self.cues[row]; self.start.setText(stamp(cue['start'])); self.end.setText(stamp(cue['end'])); self.text.setPlainText(cue['text']); self.cps.setText(f'{cps(cue):.1f} karakter/sn')

    def editor_value(self):
        from AltyaziMotoru import millis
        from AltyaziAraclari import validate_cues
        cue=dict(start=millis(self.start.text()),end=millis(self.end.text()),text=self.text.toPlainText().strip())
        validate_cues([cue]);return cue

    def editor_dirty(self):
        if not 0<=self.active_row<len(self.cues):return False
        try:return self.editor_value()!=self.cues[self.active_row]
        except ValueError:return True

    def is_dirty(self):
        origin=getattr(self,'sub_origin',None) or getattr(self,'embedded_origin',None)
        working_changed=bool(origin and self.cues!=origin.get('baseline',self.saved_cues))
        return self.path is not None and (working_changed or self.cues!=self.saved_cues or self.editor_dirty())

    def snapshot(self):
        self.history.append(copy.deepcopy(self.cues)); self.history=self.history[-100:];self.future=[]

    def commit(self):
        row=self.active_row
        if row<0: return True
        try:
            updated=self.editor_value()
            if updated!=self.cues[row]: self.snapshot(); self.cues[row]=updated; self.render(); self.autosave()
            return True
        except Exception as exc:
            W.QMessageBox.warning(self,'Satır güncellenemedi',str(exc)); return False

    def undo(self):
        if self.editor_dirty():
            try:self.editor_value()
            except ValueError:self.load_editor(self.active_row);return
            if not self.commit():return
        if self.history:self.future.append(copy.deepcopy(self.cues));self.cues=self.history.pop();self.render();self.autosave()

    def redo(self):
        if not self.commit():return
        if self.future:self.history.append(copy.deepcopy(self.cues));self.cues=self.future.pop();self.render();self.autosave()

    def analyze(self):
        if not self.commit():return
        from AltyaziMotoru import issues
        result=issues(self.cues); self.render()
        self.owner.statusBar().showMessage(f'{len(result)} satırda zaman çakışması, okuma hızı veya uzunluk uyarısı var.',10000)

    def shift_time(self):
        if not self.commit():return
        amount=self.shift.value()
        if not self.cues or not amount: return
        if any(c['start']+amount<0 for c in self.cues): W.QMessageBox.warning(self,'Zamanlama','Kaydırma negatif başlangıç zamanı oluşturuyor.'); return
        if not self.owner.confirm('Tüm satırlar kaydırılsın mı?',f'{len(self.cues)} satır, {amount:+d} ms'): return
        from AltyaziAraclari import affine
        try:after=affine(self.cues,1,offset=amount)
        except ValueError as exc:W.QMessageBox.warning(self,'Zamanlama',str(exc));return
        self.snapshot()
        self.cues=after; self.render(); self.autosave()

    def save(self):
        if getattr(self,'sub_origin',None) or getattr(self,'embedded_origin',None):return self.export_srt()
        if not self.path or not self.commit():return
        if self.autosave():
            self.owner.statusBar().showMessage('Kaynak SRT güncellendi: '+str(self.path),8000)


class MainWindow(W.QMainWindow):
    def __init__(self):
        super().__init__(); self.setAcceptDrops(True); self.setWindowTitle('MediAsist · Akıllı Medya Arşiv ve İşlem Asistanı'); self.setMinimumSize(960,620)
        from UygulamaAyarlari import load,startup_size
        self.preferences=load();self.resize(*startup_size(self.preferences,self.screen().availableGeometry()))
        self.setWindowIcon(G.QIcon(str(ASSETS/'tasarim'/'MediAsist.ico'))); self._task=None
        central=W.QWidget(); self.setCentralWidget(central); outer=W.QHBoxLayout(central); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        sidebar=W.QFrame(); sidebar.setObjectName('sidebar'); sidebar.setFixedWidth(190); sl=W.QVBoxLayout(sidebar); sl.setContentsMargins(15,10,15,14); sl.setSpacing(8)
        self.logo_label=label('');self.logo_label.setAccessibleName('MediAsist logosu')
        self.logo_label.setPixmap(G.QIcon(str(ASSETS/'tasarim'/'MediAsist.ico')).pixmap(48,48))
        self.logo_label.setAlignment(C.Qt.AlignmentFlag.AlignCenter);self.logo_label.setFixedHeight(48);sl.addWidget(self.logo_label)
        self.brand_name=label('MediAsist');self.brand_name.setObjectName('brandName');self.brand_name.setAlignment(C.Qt.AlignmentFlag.AlignCenter);self.brand_name.setFixedHeight(26);sl.addWidget(self.brand_name);sl.addSpacing(4)
        self.nav={}
        for text in ['Arşiv Düzenleyici','İsimlendirme','Altyazı Stüdyosu','MKV Merkezi','İşlem Merkezi','Kurtarma Merkezi']:
            b=button(text,lambda checked=False,n=text:self.navigate(n),'nav'); b.setCheckable(True); sl.addWidget(b); self.nav[text]=b
        sl.addStretch();self.sidebar_layout=sl;self.settings_button=button('Ayarlar',self.show_settings);sl.addWidget(self.settings_button);self.install_button=button('Bileşenler',self.show_installation_status,tooltip='Pakete dahil medya araçları, dahili Türkçe denetim ve isteğe bağlı Word bağlantısının durumu.');sl.addWidget(self.install_button)
        from update_ui import display_version
        from update_config import CONFIG
        self.update_button=button('Güncellemeler',lambda:None,tooltip='Güncellemeleri kontrol et; yeni sürüm varsa güncelleştir.');sl.addWidget(self.update_button)
        self.version_label=label(display_version(CONFIG['version']),'muted');self.version_label.setObjectName('sidebar_version');self.version_label.setAlignment(C.Qt.AlignmentFlag.AlignLeft|C.Qt.AlignmentFlag.AlignVCenter)
        # Installed release version opens its matching published Windows installer.
        from html import escape as html_escape
        from urllib.parse import quote
        release_version=CONFIG['version'];release_tag=CONFIG['tag_prefix']+release_version
        installer_name=CONFIG['asset_prefix']+'-'+release_version+'-Setup-x64.exe'
        installer_url=('https://github.com/'+CONFIG['repository']+'/releases/download/'
                       +quote(release_tag,safe='')+'/'+quote(installer_name,safe=''))
        self.version_label.setTextFormat(C.Qt.TextFormat.RichText)
        self.version_label.setText('<a href="'+html_escape(installer_url,quote=True)+'">'+html_escape(display_version(release_version))+'</a>')
        self.version_label.setOpenExternalLinks(True)
        self.version_label.setTextInteractionFlags(C.Qt.TextInteractionFlag.TextBrowserInteraction)
        self.version_label.setToolTip('Bu sürümün Windows kurulum dosyasını GitHub üzerinden indir.')
        self.version_label.setCursor(C.Qt.CursorShape.PointingHandCursor)
        sl.addWidget(self.version_label)
        for control in (self.settings_button,self.install_button):
            control.setCheckable(True)
            control.setObjectName('sidebar_action')
            control.setSizePolicy(W.QSizePolicy.Policy.Expanding,W.QSizePolicy.Policy.Fixed)
            control.setMinimumHeight(38)
        self.sidebar_controls=[self.update_button,self.settings_button,self.install_button]
        outer.addWidget(sidebar)
        workspace=W.QWidget(); workspace.setObjectName('workspace'); wl=W.QVBoxLayout(workspace); wl.setContentsMargins(0,0,0,0); wl.setSpacing(0)
        self.stop_button=button('Durdur',self.stop_task)
        self.statusBar().addPermanentWidget(self.stop_button);self.stop_button.hide()
        self.notice_panel=W.QFrame();self.notice_panel.setObjectName('card');nl=W.QHBoxLayout(self.notice_panel)
        self.notice_text=W.QLabel();self.notice_text.setWordWrap(False);self.notice_text.setObjectName('noticeText');self.notice_text.setMaximumHeight(32);nl.addWidget(self.notice_text,1)
        self.notice_panel.setMaximumHeight(54)
        nl.addWidget(button('Kapat',self.notice_panel.hide));wl.addWidget(self.notice_panel);self.notice_panel.hide()
        self.stack=W.QStackedWidget(); self.stack.setContentsMargins(18,18,18,12); wl.addWidget(self.stack,1); outer.addWidget(workspace,1)
        from ModernModuller import ReviewPage,MKVPage,RecoveryPage,ArchivePage,wire_naming
        self.aux_wrappers={};self.last_workspace='İsimlendirme'
        self.pages={}; self.naming=NamingPage(self); wire_naming(self.naming)
        self.archive=ArchivePage(self); self.studio=StudioPage(self,column=True); self.review=ReviewPage(self)
        from StudioAraclari import wire_studio
        wire_studio(self.studio)
        from DualStudio import DualStudioWorkspace
        self.studio_workspace=DualStudioWorkspace(self,self.studio,self.review)
        self.studio_tabs=W.QTabWidget();self.studio_tabs.setObjectName('studioTabs');self.studio_tabs.setUsesScrollButtons(True)
        self.studio_tabs.addTab(self.studio_workspace,'Düzenleme');self.studio_tabs.setTabToolTip(0,'Metin, zamanlama, yazım denetimi ve video önizleme')
        from AltyaziEslemeEkrani import PairPage
        self.pairing=PairPage(self);self.studio_tabs.addTab(self.pairing,'Eşleştirme');self.studio_tabs.setTabToolTip(1,'Video ve altyazı dosyalarını eşleştir');self.studio_tabs.currentChanged.connect(lambda _:C.QTimer.singleShot(0,self.adapt_layouts));self.studio_tabs.currentChanged.connect(self.clear_page_notice)
        from OtomatikSenkronEkrani import AutoSyncPage
        self.auto_sync=AutoSyncPage(self);self.studio_tabs.addTab(self.auto_sync,'Toplu senkron');self.studio_tabs.setTabToolTip(2,'Birden fazla altyazıyı ses analiziyle otomatik senkronla')
        self.mkv=MKVPage(self); self.recovery=RecoveryPage(self)
        from IslemMerkezi import OperationCenter
        self.operation_center=OperationCenter(self)
        for name,widget in [('Arşiv Düzenleyici',self.archive),('İsimlendirme',self.naming),('Altyazı Stüdyosu',self.studio_tabs),('MKV Merkezi',self.mkv),('İşlem Merkezi',self.operation_center),('Kurtarma Merkezi',self.recovery)]:
            self.pages[name]=widget; widget.setObjectName('workspace')
            scroll=W.QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(widget); scroll.setMinimumWidth(0)
            self.stack.addWidget(scroll)
            if not hasattr(self,'page_wrappers'): self.page_wrappers={}
            self.page_wrappers[name]=scroll
        from ReferansYerlesim import arrange_window
        arrange_window(self)
        from UygulamaAyarlari import apply_preferences
        apply_preferences(self,self.preferences)
        from PanelWidgets import register
        register(self)
        self.navigate(self.preferences['start_page']);self.adapt_layouts(); self.statusBar().showMessage('Hazır · Değişiklikler son onaydan sonra uygulanır.')

    def clear_page_notice(self):
        if getattr(self,'_notice_scope',None)!='application':
            self.notice_panel.hide();self.notice_text.clear();self.statusBar().clearMessage()

    def show_notice(self,title,text,level='info',scope=None):
        self._notice_scope=scope or getattr(self,'current_menu',None)
        summary=str(title)+' · '+str(text).replace('\n',' ')[:160]
        self.notice_text.setText(summary);self.notice_text.setToolTip(str(text));self.notice_panel.show()
        self.notice_panel.setAccessibleName(title)
        self.statusBar().showMessage(title,7000)

    def show_auxiliary(self,name,widget):
        old=self.aux_wrappers.get(name)
        scroll=W.QScrollArea();scroll.setWidgetResizable(True);widget.setObjectName('workspace');scroll.setWidget(widget)
        # One consistent navigation control for every auxiliary workspace.
        shell=W.QWidget();shell.setObjectName('workspace')
        shell_layout=W.QVBoxLayout(shell);shell_layout.setContentsMargins(10,8,10,8);shell_layout.setSpacing(4)
        back=button('← Geri',self.return_to_workspace,tooltip='Önceki ana çalışma alanına dön.')
        back.setAccessibleName('Geri');back.setObjectName('auxiliaryBack')
        navigation=W.QHBoxLayout();navigation.addWidget(back);navigation.addStretch()
        shell_layout.addLayout(navigation);shell_layout.addWidget(scroll,1)
        shell.auxiliary_back_button=back
        self.aux_wrappers[name]=shell;self.stack.addWidget(shell)
        if old is not None:self.stack.removeWidget(old);old.deleteLater()
        self.navigate(name)

    def return_to_workspace(self):
        self.navigate(self.last_workspace)

    def show_settings(self):
        from UygulamaAyarlari import show_settings
        show_settings(self)

    def adapt_layouts(self):
        # QTimer callbacks can run after Qt has destroyed child C++ widgets.
        # A Python attribute can still hold an invalid Shiboken wrapper.
        if not hasattr(self,'archive') or not shiboken6.isValid(self):return
        required=('studio_tabs','studio','review','pairing','auto_sync',
                  'studio_workspace','naming','archive','mkv','recovery')
        for name in required:
            widget=getattr(self,name,None)
            if widget is None or not shiboken6.isValid(widget):return
        active_tab=self.studio_tabs.currentWidget()
        for page in [self.studio,self.review,self.pairing,self.auto_sync]:
            visible=(active_tab is self.studio_workspace and page in (self.studio,self.review)) or active_tab is page
            page.setSizePolicy(W.QSizePolicy.Policy.Expanding if visible else W.QSizePolicy.Policy.Ignored,
                               W.QSizePolicy.Policy.Preferred if visible else W.QSizePolicy.Policy.Ignored)
        panel=self.archive.profile_panel
        width=round(self.archive.profile_width*max(.72,min(1.12,self.width()/1672)))
        panel.setFixedWidth(width)
        viewport=self.page_wrappers['İsimlendirme'].viewport()
        if viewport.width()>0:self.naming.fit_profile_panel(viewport.width())
        for page in [self.naming,self.archive,self.studio_tabs,self.mkv,self.recovery]:
            for grid in page.findChildren(W.QGridLayout):
                if isinstance(grid,ActionGrid) and grid not in (self.naming.command_grid,self.naming.file_actions):grid.reflow()
            for box in page.findChildren(W.QHBoxLayout):
                widgets=[box.itemAt(i).widget() for i in range(box.count()) if box.itemAt(i).widget() is not None]
                if sum(isinstance(w,W.QPushButton) for w in widgets)<3:continue
                need=sum(w.minimumSizeHint().width() for w in widgets)+max(0,len(widgets)-1)*max(0,box.spacing())
                parent=box.parentWidget();available=parent.width()-40 if parent else self.width()-230
                box.setDirection(W.QBoxLayout.Direction.LeftToRight)

        from ReferansYerlesim import adapt_window
        adapt_window(self)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'archive'):self.adapt_layouts()

    def show_installation_status(self, prompt_missing=False):
        if 'Bileşenler' in self.aux_wrappers:
            self.navigate('Bileşenler');return
        from ModernModuller import show_installation_status
        show_installation_status(self, prompt_missing=prompt_missing)

    def navigate(self,name):
        if name!=getattr(self,'current_menu',None):self.clear_page_notice()
        self.current_menu=name
        wrapper=self.page_wrappers.get(name) or self.aux_wrappers[name]
        if name in self.pages:self.last_workspace=name
        self.stack.setCurrentWidget(wrapper)
        for key,b in self.nav.items(): b.setChecked(key==name)
        if hasattr(self,'settings_button'):self.settings_button.setChecked(name=='Ayarlar');self.install_button.setChecked(name=='Bileşenler')
        if name=='Arşiv Düzenleyici':C.QTimer.singleShot(0,self.archive.auto_analyze_saved_root)
        C.QTimer.singleShot(0,self.adapt_layouts)

    def dragEnterEvent(self,event):
        if self._task is None and not getattr(self,'_inline_panels',[]) and self.current_menu in self.pages and event.mimeData().hasUrls():event.acceptProposedAction()

    def dropEvent(self,event):
        self.handle_dropped_paths([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]);event.acceptProposedAction()

    def handle_dropped_paths(self,paths):
        if self.current_menu not in self.pages:
            self.statusBar().showMessage('Dosya eklemek için ilgili çalışma alanını açın.',6000);return False
        self.add_media_inputs(paths,self.current_menu,getattr(self,'media_recursive',True))

    def add_media_inputs(self,paths,destination,recursive=True,studio_page=None):
        if getattr(self,'_inline_panels',[]):
            self.statusBar().showMessage('Önce açık formu uygulayın veya kapatın.',6000);return False
        if self._task is not None:
            self.statusBar().showMessage('İşlem bitince dosyaları yeniden bırakın.',6000);return False
        from IceriAktarmaEkrani import import_inputs
        if studio_page is not None:return import_inputs(self,paths,destination,recursive,studio_page=studio_page)
        return import_inputs(self,paths,destination,recursive)

    def confirm(self,title,text):
        return W.QMessageBox.question(self,title,text,W.QMessageBox.StandardButton.Yes|W.QMessageBox.StandardButton.No,W.QMessageBox.StandardButton.No)==W.QMessageBox.StandardButton.Yes

    def show_plan(self,title,jobs,approve):
        dialog=W.QDialog(self); dialog.setWindowTitle(title); dialog.resize(1050,620); layout=W.QVBoxLayout(dialog); layout.setContentsMargins(26,26,26,26); layout.setSpacing(18)
        layout.addWidget(label(title,'section')); view=table(['MEVCUT DOSYA','YENİ HEDEF']); view.setRowCount(len(jobs))
        for i,(s,t) in enumerate(jobs):
            for j,value in enumerate([str(s),str(t)]):
                item=W.QTableWidgetItem(value); item.setToolTip(value); view.setItem(i,j,item)
        view.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch); layout.addWidget(view,1)
        layout.addWidget(label('Tüm hedefleri kontrol edin. Mevcut dosyaların üzerine yazılmaz.','muted',True))
        actions=W.QHBoxLayout(); actions.addStretch(); actions.addWidget(button('Kapat' if not approve else 'Vazgeç',dialog.reject))
        if approve: actions.addWidget(button('Onayla ve uygula',dialog.accept,'primary'))
        layout.addLayout(actions); return dialog.exec()==W.QDialog.DialogCode.Accepted

    def open_review(self,page=None):
        page=page or self.studio_workspace.active
        review=page.review_panel
        self.navigate('Altyazı Stüdyosu')
        self.studio_tabs.setCurrentWidget(self.studio_workspace)
        if not page.commit():return
        if review.isVisible():
            review.hide()
            return
        paths=[str(p) for p in ([page.path] if page.path else []) if p.suffix.lower()=='.srt']
        review.show()
        page.review_host.setSizes([580,410])
        if not paths:
            self.statusBar().showMessage('Yazım ve onarım için önce bir SRT ekleyin.',6000)
            return
        def load(cancel,progress):
            from OnarmaOnizleme import Review
            found=[]
            for index,path in enumerate(paths):
                if cancel.is_set():break
                progress(f'Yazım kontrolüne hazırlanıyor {index+1}/{len(paths)}')
                found.append(Review.load(path))
            return found
        self.run_task(load,lambda reviews:review.replace(reviews) if reviews else None)

    def files_moved(self,jobs):
        mapping={str(s.resolve()).casefold():t for s,t in jobs if s!=t}
        for page in [self.naming,self.archive]:
            for row in page.rows:
                target=mapping.get(str(row['path'].resolve()).casefold())
                if target is not None:row['path']=target
            page.refresh()

    def run_file_jobs(self,jobs,completed):
        jobs=list(jobs)
        def work(cancel,progress):
            error='';journal=None
            try:journal=execute(jobs,BASE/'Raporlar',cancel,progress)
            except Exception as exc:error=str(exc)
            moved=[(s,t) for s,t in jobs if s!=t and not s.exists() and t.is_file()]
            return dict(journal=journal,error=error,moved=moved)
        def done(result):
            self.files_moved(result['moved'])
            self.statusBar().showMessage(f"{len(result['moved'])} dosya tamamlandı. Günlük: {result['journal'] or BASE/'Raporlar'}",15000)
            completed(result)
            from IceriAktarma import cleanup_unused_staging
            cleanup_unused_staging(self)
            if result['error']:
                details='\n'.join(str(s)+' → '+str(t) for s,t in result['moved'])
                W.QMessageBox.warning(self,'İşlem durduruldu',result['error']+'\nTamamlanan ve hedefte kalan dosyalar:\n'+(details or 'Yok; kaynak konumlarını kontrol edin.'))
        return self.run_task(work,done)

    def run_task(self,function,completed):
        if self._task is not None:
            self.statusBar().showMessage('Önce devam eden işlemi tamamlayın.',6000);return False
        from ModernModuller import Task
        worker=Task(function,self);self._task=worker;state={}
        self.operation_center.record('Sürüyor','İşlem başlatıldı.')
        self.stack.setEnabled(False)
        if hasattr(self,'archive'):self.archive.archive_check_button.setText('İşlem sürüyor…')
        for b in self.nav.values():b.setEnabled(False)
        self.stop_button.show();self.stop_button.setEnabled(True)
        worker.progress.connect(lambda text:(self.statusBar().showMessage(text),self.operation_center.record('Sürüyor',text)))
        worker.result.connect(lambda result:state.update(result=result))
        worker.error.connect(lambda error:state.update(error=error))
        def finished():
            self._task=None;self.stack.setEnabled(True);self.stop_button.hide()
            if hasattr(self,'archive'):self.archive.archive_check_button.setText('Arşivi kontrol et')
            for b in self.nav.values():b.setEnabled(True)
            worker.deleteLater()
            if 'error' in state:
                self.operation_center.record('Hata',state['error'])
                W.QMessageBox.warning(self,'İşlem tamamlanamadı',state['error'])
            else:
                self.operation_center.record('Durduruldu' if worker.cancel.is_set() else 'Başarılı','İşlem tamamlandı.')
                self.statusBar().showMessage('Durduruldu; tamamlanan dosyaların sonuçları korundu.' if worker.cancel.is_set() else 'İşlem tamamlandı.',6000)
                try:completed(state.get('result'))
                except Exception as exc:W.QMessageBox.warning(self,'Sonuç görüntülenemedi',str(exc))
        worker.finished.connect(finished);worker.start();return True

    def stop_task(self):
        if self._task is not None:
            self._task.cancel.set();self.stop_button.setEnabled(False);self.statusBar().showMessage('Durdurma istendi; güvenli durma noktası bekleniyor.')

    def closeEvent(self,event):
        # Component workers are owned by this window; do not destroy a live QThread.
        if any(task.isRunning() for attr in ('_external_component_tasks','_component_status_tasks')
               for task in getattr(self,attr,[])):
            self.statusBar().showMessage('Bileşen denetimi/indirimi sürerken pencere kapatılamaz.', 5000)
            event.ignore()
            return
        if getattr(self,'_inline_panels',[]):
            self.statusBar().showMessage('Önce açık formu uygulayın veya Vazgeç / geri dön ile kapatın.',7000);event.ignore();return
        if getattr(getattr(self,'poster_panel',None),'busy',False):
            self.statusBar().showMessage('Poster işleminin tamamlanmasını bekleyin.',6000);event.ignore();return
        if self._task is not None:
            self.stop_task();event.ignore();return
        for page in self.studio_workspace.editors:
            review=page.review_panel
            if not review.guard() or not review.persist(False):event.ignore();return
            if page.is_dirty() and not self.confirm('MediAsist kapatılsın mı?','Altyazı Stüdyosu’nda kaydedilmemiş değişiklikler var.'):event.ignore();return
        for page in self.studio_workspace.editors:
            if page.video_panel is not None:page.video_panel.release()
        try:
            from UygulamaAyarlari import save
            geometry=self.normalGeometry()
            self.preferences.update(last_width=geometry.width(),last_height=geometry.height(),last_maximized=self.isMaximized())
            save(self.preferences)
        except OSError as exc:
            self.statusBar().showMessage('Pencere ayarı kaydedilemedi: '+str(exc),6000)
        event.accept()

def configure_app(app):
    # Explicit font loading also keeps test renders identical to Windows.
    fonts=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    for filename in ['calibri.ttf','calibrib.ttf','calibrii.ttf','calibril.ttf','SegUIVar.ttf','segoeui.ttf','segoeuib.ttf','seguisb.ttf','segoeuii.ttf','seguisym.ttf']:
        if (fonts/filename).is_file(): G.QFontDatabase.addApplicationFont(str(fonts/filename))
    family = 'Calibri' if 'Calibri' in G.QFontDatabase.families() else 'Segoe UI'
    font = G.QFont(family,10)
    font.setHintingPreference(G.QFont.HintingPreference.PreferDefaultHinting)
    app.setFont(font)
    if os.name!='nt':app.setStyle('Fusion')
    app.setProperty('mediasist_theme',None)
    app.setApplicationName('MediAsist');app.setOrganizationName('MediAsist')
    app.setWindowIcon(G.QIcon(str(ASSETS/'tasarim'/'MediAsist.ico')))
    if os.name=='nt':
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('MediAsist.Desktop')
        except Exception:pass
    from UygulamaAyarlari import load,apply_theme
    apply_theme(load()['theme'])

def main():
    app=W.QApplication.instance() or W.QApplication(sys.argv)
    configure_app(app)
    window=MainWindow()
    from update_ui import install_qt
    from update_config import CONFIG
    import release_updater
    window._updater=install_qt(window,CONFIG,release_updater,auto_check=getattr(sys,'frozen',False))
    if window.preferences['window']=='Son boyutu hatırla' and window.preferences['last_maximized']:window.showMaximized()
    else:window.show()
    # Setup may request the same in-app component screen that remains
    # accessible at any time after installation. Never auto-download.
    if '--bilesen-kurulum' in sys.argv:
        C.QTimer.singleShot(0, lambda: window.show_installation_status(prompt_missing=True))
    return app.exec()

if __name__=='__main__': sys.exit(main())
