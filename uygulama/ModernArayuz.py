"""MediAsist Qt desktop UI. Uses the existing, tested file-operation engine."""
import copy
import json
import os
import re
import sys
from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from Profiller import FIELDS, DEFAULTS, FOLDERS, META, LABELS, metadata, target_for, validate, execute, save_profiles
from EsAltyazi import companion_jobs

from Yollar import ANA_KLASOR as BASE, KAYNAK_KLASORU as ASSETS
PROFILE_FILE = BASE / 'Ayarlar' / 'profiller.json'
STYLE = '''
QWidget { font-family: "Segoe UI"; font-size: 13px; color: #17324d; }
QMainWindow, QWidget#workspace { background: #f5f8fb; }
QFrame#sidebar, QFrame#topbar { background: white; border: none; }
QFrame#card { background: white; border: 1px solid #e4ebf1; border-radius: 16px; }
QFrame#hero { background: #092847; border-radius: 18px; }
QFrame#preview { background: #edfafa; border: 1px solid #c9eeee; border-radius: 12px; }
QLabel { background: transparent; border: none; }
QLabel#title { font-size: 27px; font-weight: 700; color: #102e49; }
QLabel#section { font-size: 16px; font-weight: 600; }
QLabel#muted { color: #7c8d9e; font-size: 12px; }
QLabel#eyebrow { color: #009eae; font-size: 10px; font-weight: 700; }
QPushButton { background: white; border: 1px solid #e0e8ee; border-radius: 9px; padding: 10px 16px; font-weight: 600; color: #4d677d; }
QPushButton:hover { background: #eef8fa; border-color: #b6dfe5; }
QPushButton:pressed { background: #daeff3; }
QPushButton#primary { background: #092847; border: none; color: white; }
QPushButton#primary:hover { background: #145571; }
QPushButton#accent { background: #00bcd0; color: #062b43; border: none; }
QPushButton#nav { text-align: left; background: transparent; border: none; border-radius: 9px; padding: 14px 16px; color: #657c90; font-weight: 500; }
QPushButton#nav:checked { background: #e6f8fa; color: #0098ab; font-weight: 600; }
QPushButton#nav:hover { background: #f0f7fa; }
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox { background: white; border: 1px solid #dde6ed; border-radius: 8px; padding: 9px 12px; selection-background-color: #bcecf1; }
QComboBox:focus, QLineEdit:focus, QTextEdit:focus { border: 1px solid #00b9cc; }
QComboBox::drop-down { width: 25px; border: none; }
QAbstractSpinBox QLineEdit { padding: 0; border: none; background: transparent; }
QComboBox::down-arrow { image: url(DOWN_ICON); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: white; selection-background-color: #e6f8fa; padding: 6px; }
QCheckBox { spacing: 10px; padding: 3px 0; }
QCheckBox::indicator, QListWidget::indicator, QTableView::indicator { width: 17px; height: 17px; border: 1px solid #c9d8e2; border-radius: 5px; background: white; }
QCheckBox::indicator:checked, QListWidget::indicator:checked, QTableView::indicator:checked { background: #00b6c8; border-color: #00a2b5; image: url(CHECK_ICON); }
QListWidget { background: white; border: none; outline: none; padding: 0; }
QListWidget::item { border: 1px solid #e5edf2; border-radius: 9px; margin: 3px 0; padding: 10px; }
QListWidget::item:selected { background: #edfafa; color: #12465d; border-color: #b9e7ec; }
QListWidget::item:hover { background: #f5fafc; }
QTableWidget { background: white; border: none; gridline-color: transparent; outline: none; selection-background-color: #e9f7fa; selection-color: #17324d; }
QTableWidget::item { padding: 12px; border-bottom: 1px solid #edf2f6; }
QHeaderView::section { background: #f8fafc; color: #7b8d9e; border: none; border-bottom: 1px solid #e6edf2; padding: 14px 12px; font-size: 11px; font-weight: 600; }
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { width: 13px; background: #f0f5f8; margin: 0; border-radius: 6px; }
QScrollBar::handle:vertical { background: #a8c5d2; border-radius: 5px; min-height: 36px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: #70a9bc; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QTextEdit { background: #f8fafc; border: 1px solid #e4edf2; border-radius: 10px; padding: 14px; font-size: 15px; }
QSplitter::handle { background: transparent; width: 15px; }
QStatusBar { background: #f5f8fb; color: #7d8e9d; font-size: 11px; border: none; }
QDialog { background: #f5f8fb; }
QToolTip { background: #092847; color: white; border: none; padding: 8px; }
QTabWidget::pane { border: none; background: transparent; }
QTabBar::tab { background: #edf3f7; color: #6b8195; border: none; padding: 12px 22px; margin: 0 8px 8px 0; border-radius: 9px; }
QTabBar::tab:selected { background: #e0f6f8; color: #008fa5; }
QMenu { background: white; border: 1px solid #e0e9ef; padding: 8px; border-radius: 8px; }
QMenu::item { padding: 10px 18px; border-radius: 5px; }
QMenu::item:selected { background: #e6f8fa; }
'''

def label(text, role=None, wrap=False):
    item = W.QLabel(text)
    if role: item.setObjectName(role)
    item.setWordWrap(wrap or role in ('muted','title'))
    return item

def button(text, command, role=None):
    item = W.QPushButton(text)
    if role: item.setObjectName(role)
    item.setCursor(C.Qt.CursorShape.PointingHandCursor)
    item.clicked.connect(command)
    return item

def card(role='card'):
    frame = W.QFrame(); frame.setObjectName(role)
    layout = W.QVBoxLayout(frame); layout.setContentsMargins(24, 22, 24, 22); layout.setSpacing(14)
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
    view.verticalHeader().setDefaultSectionSize(62)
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
        outer = W.QVBoxLayout(self); outer.setContentsMargins(0,0,0,0); outer.setSpacing(22)
        head = W.QHBoxLayout(); titles = W.QVBoxLayout()
        self.title = label('İsimlendirme tasarımcısı', 'title'); titles.addWidget(self.title)
        titles.addWidget(label('Bileşenleri seçin, sıralayın. Sonucu uygulamadan önce görün.', 'muted'))
        head.addLayout(titles); head.addStretch(); head.addWidget(button('+  Dosya ekle', self.add, 'primary')); outer.addLayout(head)
        split = W.QHBoxLayout(); split.setSpacing(22); outer.addLayout(split, 1)
        main = W.QVBoxLayout(); main.setSpacing(18); split.addLayout(main, 1)
        files, fl = card(); main.addWidget(files, 1)
        fl.setSpacing(9)
        row = W.QHBoxLayout(); row.addWidget(label('Dosyalarınız', 'section')); row.addStretch()
        self.count = label('0 dosya', 'muted'); row.addWidget(self.count); fl.addLayout(row)
        self.files = DropTable(); self.files.setHorizontalHeaderLabels(['', 'MEVCUT DOSYA', 'YENİ AD / HEDEF', 'DURUM'])
        self.files.verticalHeader().hide(); self.files.setShowGrid(False)
        self.files.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.files.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.files.verticalHeader().setDefaultSectionSize(64)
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
        self.empty = label('Dosyalarınızı buraya sürükleyin\nveya “Dosya ekle” ile başlayın.', 'muted')
        self.empty.setAlignment(C.Qt.AlignmentFlag.AlignCenter); fl.addWidget(self.empty)
        actions = W.QHBoxLayout(); actions.addWidget(button('Bilgileri düzenle', self.edit_selected)); actions.addWidget(button('İşaretlileri listeden çıkar', self.remove)); actions.addStretch()
        self.file_actions=actions
        fl.addLayout(actions)
        fieldcard, fieldlayout = card(); main.addWidget(fieldcard)
        fieldlayout.setContentsMargins(20,12,20,12);fieldlayout.setSpacing(8)
        fieldhead = W.QHBoxLayout(); fieldhead.addWidget(label('Dosya adı düzeni', 'section')); fieldhead.addStretch()
        self.component_button=button('Bileşenleri düzenle',self.edit_components);fieldhead.addWidget(self.component_button);fieldlayout.addLayout(fieldhead)
        self.component_summary=label('','muted');self.component_summary.setSizePolicy(W.QSizePolicy.Policy.Ignored,W.QSizePolicy.Policy.Preferred);fieldlayout.addWidget(self.component_summary)
        self.components_dialog=W.QDialog(self);self.components_dialog.setWindowTitle('Dosya adı bileşenleri');self.components_dialog.resize(620,700)
        editor_layout=W.QVBoxLayout(self.components_dialog);editor_layout.setContentsMargins(24,24,24,24);editor_layout.setSpacing(14);editor_layout.addWidget(label('Sürükleyin, sıralayın, kullanacaklarınızı seçin.','section'))
        editor_layout.addWidget(label('Seçimler canlı önizlemeye yansır. Kalıcı saklamak için Profili kaydet düğmesini kullanın.','muted',True))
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
        right, rl = card(); right.setFixedWidth(280); self.profile_panel=right; self.content_split=split; split.addWidget(right)
        rl.setSpacing(4);rl.setContentsMargins(20,16,20,16)
        rl.addWidget(label('Profil ayarları', 'section'))
        self.kind = combo(['Dizi','Film'], self.change_kind)
        self.profile = combo(list(self.profiles)); self.profile.setEditable(True); self.profile.activated.connect(self.load_profile)
        self.separator = combo([' - ','.',' ','_'], self.refresh)
        self.group_separator=combo(['-','.','Bileşen ayırıcısı'],self.refresh)
        self.folder = combo(FOLDERS, self.refresh)
        for text, control in [('İçerik türü',self.kind),('İsimlendirme profili',self.profile),('Bileşen ayırıcı',self.separator),('Yayıncı öncesi ayırıcı',self.group_separator)]:
            rl.addWidget(label(text,'muted')); rl.addWidget(control)
        self.folder.hide()
        rl.addWidget(label('Dosyalar mevcut klasörlerinde kalır. Klasör taşıma için Arşiv Düzenleyici’yi kullanın.','muted',True))
        self.year = W.QCheckBox('Yayın yılını paranteze al'); self.year.toggled.connect(self.refresh); rl.addWidget(self.year)
        self.sync_title=W.QCheckBox('Adlandırırken MKV iç başlığını eşitle');rl.addWidget(self.sync_title)
        self.subtitles = W.QCheckBox('Eş altyazıları birlikte taşı'); self.subtitles.toggled.connect(self.refresh); rl.addWidget(self.subtitles)
        rl.addWidget(button('Eş altyazıları göster', self.subtitle_preview))
        rl.addWidget(button('Profili kaydet', self.save_profile))
        rl.addStretch()
        self.notice = label('Önce hedefleri kontrol edin.\nMevcut dosyaların üzerine yazılmaz.', 'muted', True); rl.addWidget(self.notice)
        rl.addWidget(button('Onayla ve uygula  →', self.apply, 'primary'))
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

    def update_component_summary(self):
        text='  ›  '.join(FIELDS[key] for key in self.current()['fields']) or 'Henüz bileşen seçilmedi'
        self.component_summary.setToolTip(text)
        self.component_summary.setText(self.component_summary.fontMetrics().elidedText(text,C.Qt.TextElideMode.ElideRight,max(100,self.component_summary.width())))

    def load_profile(self, *args):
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
            if str(path).casefold() in known or not path.is_file() or path.suffix.lower() not in {'.mkv','.mp4','.avi','.m4v','.ts','.wmv'}: continue
            try:
                self.rows.append(dict(path=path,base=path.parent,data=metadata(path,self.kind.currentText()),kind=self.kind.currentText(),checked=True)); known.add(str(path).casefold())
            except Exception as exc: errors.append(path.name+': '+str(exc))
        self.refresh()
        if errors: W.QMessageBox.warning(self,'Eklenemeyen dosyalar','\n'.join(errors))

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
                row['target']=None; row['error']=''
                try:
                    row['target']=row['path'].with_name(row['override_filename']) if row.get('override_filename') else target_for(row['path'],row['data'],dict(profile,folder='Klasörleme yok'),row['kind'])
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
                if changes:target.pop('override_filename',None)
            dialog.accept(); self.refresh()
        outer.addWidget(button('Bilgileri uygula',commit,'primary')); dialog.exec()

    def remove(self):
        self.rows=[r for r in self.rows if not r['checked']]; self.refresh()

    def template_settings(self):
        dialog=W.QDialog(self); dialog.setWindowTitle('Klasör ve S00 şablonları'); dialog.setMinimumWidth(650)
        layout=W.QVBoxLayout(dialog); layout.setContentsMargins(26,26,26,26); layout.setSpacing(14)
        layout.addWidget(label('Kendi klasör düzeniniz','section')); controls={}
        for key,text,default in [('root_template','Ana klasör','{title} ({series_years})'),('season_template','Sezon klasörü','{title} {season} ({season_years})'),('special_template','S00 (boşsa sezon şablonu)','')]:
            layout.addWidget(label(text,'muted')); control=W.QLineEdit(self.extras.get(key,default)); layout.addWidget(control); controls[key]=control
        layout.addWidget(label('Ana ve sezon şablonları için “Özel şablon” düzenini seçin.\nAlanlar: {title}, {year}, {season}, {season_number}, {series_years},\n{season_years}, {start_year}, {end_year}, {season_first}, {season_last}','muted',True))
        def commit():
            self.extras.update({k:v.text().strip() for k,v in controls.items()}); dialog.accept(); self.refresh()
        layout.addWidget(button('Önizlemeye uygula',commit,'primary')); dialog.exec()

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
            journal=execute(jobs,BASE/'Raporlar')
            self.owner.files_moved(jobs)
            self.rows=[r for r in self.rows if id(r) not in completed_ids]
            self.refresh(); self.owner.statusBar().showMessage(f'{len(completed_ids)} dosya adlandırıldı ve listeden kaldırıldı. İşlem günlüğü: '+str(journal),15000)
            if self.sync_title.isChecked():
                paths=[r['path'] for r in selected]
                def work(cancel,progress):
                    from IcBaslik import esitle
                    results=[]
                    for path in paths:
                        if cancel.is_set():break
                        progress('İç başlık eşitleniyor: '+path.name);results.append(path.name+': '+esitle(path))
                    return results
                self.owner.run_task(work,lambda results:W.QMessageBox.information(self,'İç başlık sonuçları','\n'.join(results)))
        except Exception as exc: W.QMessageBox.warning(self,'İşlem durduruldu',str(exc))

class StudioPage(W.QWidget):
    def __init__(self,owner):
        super().__init__(); self.owner=owner; self.path=None; self.cues=[]; self.history=[]; self.future=[]; self.saved_raw=None; self.saved_cues=[]; self.active_row=-1
        outer=W.QVBoxLayout(self); outer.setContentsMargins(0,0,0,0); outer.setSpacing(20)
        head=W.QHBoxLayout(); titles=W.QVBoxLayout(); titles.addWidget(label('Altyazı Stüdyosu','title')); titles.addWidget(label('Metni düzenleyin, zamanlamayı kontrol edin. Orijinali koruyarak kaydedin.','muted')); head.addLayout(titles); head.addStretch(); head.addWidget(button('Video önizleme',self.open_video_preview)); head.addWidget(button('SRT dosyası aç',self.open,'primary')); outer.addLayout(head)
        self.video_panel=None;self.preview_split=W.QSplitter(C.Qt.Orientation.Horizontal);self.preview_split.setChildrenCollapsible(False)
        box,bl=card();self.preview_split.addWidget(box);outer.addWidget(self.preview_split,1)
        info=W.QHBoxLayout(); self.filename=label('Bir altyazı dosyası seçin','section'); self.stats=label('0 satır','eyebrow'); info.addWidget(self.filename); info.addStretch(); info.addWidget(self.stats); bl.addLayout(info)
        self.lines=table(['SATIR','BAŞLANGIÇ','BİTİŞ','METİN','DURUM']); self.lines.horizontalHeader().setSectionResizeMode(3,W.QHeaderView.ResizeMode.Stretch); self.lines.setColumnWidth(0,64); self.lines.setColumnWidth(1,150); self.lines.setColumnWidth(2,150); self.lines.setColumnWidth(4,170); self.lines.setMinimumHeight(160); self.lines.currentCellChanged.connect(self.select); bl.addWidget(self.lines,1)
        timebar=W.QHBoxLayout(); self.start=W.QLineEdit(); self.end=W.QLineEdit(); self.start.setPlaceholderText('00:00:00,000'); self.end.setPlaceholderText('00:00:00,000')
        timebar.addWidget(label('Başlangıç','muted')); timebar.addWidget(self.start); timebar.addSpacing(15); timebar.addWidget(label('Bitiş','muted')); timebar.addWidget(self.end); self.cps=label('— karakter/sn','eyebrow'); timebar.addWidget(self.cps); bl.addLayout(timebar)
        self.text=W.QTextEdit(); self.text.setPlaceholderText('Bir altyazı satırı seçtiğinizde metin burada görünür.'); self.text.setMaximumHeight(145); bl.addWidget(self.text)
        editbar=W.QHBoxLayout(); editbar.addWidget(button('Satırı güncelle',self.commit)); editbar.addWidget(button('Geri al',self.undo)); editbar.addWidget(button('Yinele',self.redo)); editbar.addStretch(); editbar.addWidget(button('Word / gelişmiş onarım',owner.open_review)); bl.addLayout(editbar)
        bottom=W.QHBoxLayout(); bottom.addWidget(button('Hata analizi',self.analyze)); self.shift=W.QSpinBox(); self.shift.setButtonSymbols(W.QAbstractSpinBox.ButtonSymbols.NoButtons); self.shift.setRange(-3600000,3600000); self.shift.setSuffix(' ms'); self.shift.setSingleStep(100); self.shift.setToolTip('Negatif: daha erken, pozitif: daha geç'); bottom.addWidget(self.shift); bottom.addWidget(button('Zamanı kaydır',self.shift_time)); bottom.addStretch(); bottom.addWidget(button('Yeni SRT olarak kaydet',self.save,'primary')); outer.addLayout(bottom)
        outer.addWidget(label('Video önizleme ile satır zamanını görüntü üzerinde doğrulayın. Word denetimi ve inceleme oturumları Yazım ve onarım sekmesindedir.','muted',True))

    def open_video_preview(self):
        if self.video_panel is None:
            try:
                from VideoOnizleme import VideoPanel
                self.video_panel=VideoPanel(self);self.preview_split.addWidget(self.video_panel)
            except ImportError as exc:
                W.QMessageBox.warning(self,'Video önizleme açılamadı','Video bileşenleri yüklenemedi. MediAsist güncellemesini kontrol edin.\n'+str(exc));return
        self.video_panel.show();self.preview_split.setSizes([700,430])
        if self.video_panel.path is None:self.video_panel.open_video()

    def open(self):
        if self.is_dirty() and not self.owner.confirm('Başka dosya açılsın mı?','Kaydedilmemiş düzenlemeler ve editördeki metin bırakılacak.'): return
        name,_=W.QFileDialog.getOpenFileName(self,'SRT dosyası','','Altyazı (*.srt)')
        if name:
            try: self.load_path(Path(name))
            except Exception as exc: W.QMessageBox.warning(self,'SRT açılamadı',str(exc))

    def load_path(self,path):
        from AltyaziMotoru import read_srt
        raw,cues=read_srt(path)
        self.path=path; self.saved_raw=raw; self.cues=cues; self.history=[]; self.future=[]; self.saved_cues=copy.deepcopy(cues); self.active_row=-1; self.filename.setText(path.name); self.render()

    def render(self):
        from AltyaziMotoru import stamp, issues
        index=max(0,self.lines.currentRow()); self.lines.blockSignals(True); self.lines.setRowCount(len(self.cues)); found=issues(self.cues)
        for i,cue in enumerate(self.cues):
            for j,value in enumerate([str(i+1),stamp(cue['start']),stamp(cue['end']),cue['text'].replace('\n',' / '),' · '.join(found.get(i,[])) or 'Uygun']):
                item=W.QTableWidgetItem(value); item.setToolTip(value); self.lines.setItem(i,j,item)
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
        return self.path is not None and (self.cues!=self.saved_cues or self.editor_dirty())

    def snapshot(self):
        self.history.append(copy.deepcopy(self.cues)); self.history=self.history[-100:];self.future=[]

    def commit(self):
        row=self.active_row
        if row<0: return True
        try:
            updated=self.editor_value()
            if updated!=self.cues[row]: self.snapshot(); self.cues[row]=updated; self.render()
            return True
        except Exception as exc:
            W.QMessageBox.warning(self,'Satır güncellenemedi',str(exc)); return False

    def undo(self):
        if self.editor_dirty():
            try:self.editor_value()
            except ValueError:self.load_editor(self.active_row);return
            if not self.commit():return
        if self.history:self.future.append(copy.deepcopy(self.cues));self.cues=self.history.pop();self.render()

    def redo(self):
        if not self.commit():return
        if self.future:self.history.append(copy.deepcopy(self.cues));self.cues=self.future.pop();self.render()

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
        self.snapshot()
        self.cues=[dict(c,start=c['start']+amount,end=c['end']+amount) for c in self.cues]; self.render()

    def save(self):
        from AltyaziMotoru import save_srt
        if not self.path: return
        if not self.commit(): return
        if not self.owner.confirm('Yeni SRT kaydedilsin mi?','Düzenlenen altyazı yeni sürüm olarak kaydedilecek. Kaynak SRT korunacak.'): return
        try:
            target=save_srt(self.path,self.saved_raw,self.cues); self.saved_cues=copy.deepcopy(self.cues); self.owner.statusBar().showMessage('Yeni dosya kaydedildi: '+str(target),15000)
        except Exception as exc: W.QMessageBox.warning(self,'Kayıt durduruldu',str(exc))

class MainWindow(W.QMainWindow):
    def __init__(self):
        super().__init__(); self.setAcceptDrops(True); self.setWindowTitle('MediAsist · Akıllı Medya Arşiv ve İşlem Asistanı'); self.setMinimumSize(960,620)
        from UygulamaAyarlari import load,startup_size
        self.preferences=load();self.resize(*startup_size(self.preferences,self.screen().availableGeometry()))
        self.setWindowIcon(G.QIcon(str(ASSETS/'tasarim'/'MediAsist-logo.png'))); self._task=None
        central=W.QWidget(); self.setCentralWidget(central); outer=W.QHBoxLayout(central); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        sidebar=W.QFrame(); sidebar.setObjectName('sidebar'); sidebar.setFixedWidth(190); sl=W.QVBoxLayout(sidebar); sl.setContentsMargins(15,24,15,22); sl.setSpacing(8)
        logo=label(''); logo.setPixmap(G.QPixmap(str(ASSETS/'tasarim'/'MediAsist-logo.png')).scaled(160,70,C.Qt.AspectRatioMode.KeepAspectRatio,C.Qt.TransformationMode.SmoothTransformation)); logo.setFixedHeight(75); sl.addWidget(logo); sl.addSpacing(20); sl.addWidget(label('   ÇALIŞMA ALANI','muted')); sl.addSpacing(10)
        self.nav={}
        for text in ['Arşiv Düzenleyici','İsimlendirme','Altyazı Stüdyosu','MKV Merkezi','Kurtarma Merkezi']:
            b=button(text,lambda checked=False,n=text:self.navigate(n),'nav'); b.setCheckable(True); sl.addWidget(b); self.nav[text]=b
        sl.addStretch();sl.addWidget(button('Ayarlar',self.show_settings)); sl.addSpacing(10);self.install_button=button('Kurulum durumu',self.show_installation_status);sl.addWidget(self.install_button); sl.addWidget(label('  ●  Tüm araçlar bu pencerede','eyebrow')); outer.addWidget(sidebar)
        workspace=W.QWidget(); workspace.setObjectName('workspace'); wl=W.QVBoxLayout(workspace); wl.setContentsMargins(0,0,0,0); wl.setSpacing(0)
        top=W.QFrame(); top.setObjectName('topbar'); top.setFixedHeight(58); tl=W.QHBoxLayout(top); tl.setContentsMargins(32,0,32,0)
        self.crumb=label('Çalışma alanı / İsimlendirme','muted'); tl.addWidget(self.crumb); tl.addStretch(); self.stop_button=button('Durdur',self.stop_task); self.stop_button.hide(); tl.addWidget(self.stop_button); tl.addWidget(label('MEDİASİST  ·  MODERN MASAÜSTÜ','eyebrow')); wl.addWidget(top)
        self.stack=W.QStackedWidget(); self.stack.setContentsMargins(18,18,18,12); wl.addWidget(self.stack,1); outer.addWidget(workspace,1)
        from ModernModuller import ReviewPage,MKVPage,RecoveryPage,ArchivePage,wire_naming
        self.pages={}; self.naming=NamingPage(self); wire_naming(self.naming)
        self.archive=ArchivePage(self); self.studio=StudioPage(self); self.review=ReviewPage(self)
        from StudioAraclari import wire_studio
        wire_studio(self.studio)
        self.studio_tabs=W.QTabWidget(); self.studio_tabs.addTab(self.studio,'Metin ve zamanlama'); self.studio_tabs.addTab(self.review,'Yazım ve onarım')
        from AltyaziEslemeEkrani import PairPage
        self.pairing=PairPage(self);self.studio_tabs.addTab(self.pairing,'Video–altyazı eşleştir');self.studio_tabs.currentChanged.connect(lambda _:C.QTimer.singleShot(0,self.adapt_layouts))
        self.mkv=MKVPage(self); self.recovery=RecoveryPage(self)
        for name,widget in [('Arşiv Düzenleyici',self.archive),('İsimlendirme',self.naming),('Altyazı Stüdyosu',self.studio_tabs),('MKV Merkezi',self.mkv),('Kurtarma Merkezi',self.recovery)]:
            self.pages[name]=widget; widget.setObjectName('workspace')
            scroll=W.QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(widget); scroll.setMinimumWidth(0)
            self.stack.addWidget(scroll)
            if not hasattr(self,'page_wrappers'): self.page_wrappers={}
            self.page_wrappers[name]=scroll
        from UygulamaAyarlari import apply_preferences
        apply_preferences(self,self.preferences)
        self.navigate(self.preferences['start_page']);self.adapt_layouts(); self.statusBar().showMessage('Hazır · Değişiklikler son onaydan sonra uygulanır.')

    def show_settings(self):
        from UygulamaAyarlari import show_settings
        show_settings(self)

    def adapt_layouts(self):
        if not hasattr(self,'archive'):return
        compact=self.width()<1150
        for page in [self.naming,self.archive]:
            panel=page.profile_panel;split=page.content_split
            split.setDirection(W.QBoxLayout.Direction.TopToBottom if compact else W.QBoxLayout.Direction.LeftToRight)
            panel.setMinimumWidth(0 if compact else 280);panel.setMaximumWidth(16777215 if compact else 280)
        grid=getattr(self.naming,'command_grid',None)
        if grid is not None:
            columns=2 if self.width()<1100 else 3 if self.width()<1350 else 4
            if getattr(self,'_toolbar_columns',None)!=columns:
                self._toolbar_columns=columns
                for i,control in enumerate(self.naming.toolbar_controls):grid.removeWidget(control);grid.addWidget(control,i//columns,i%columns)
        for page in [self.naming,self.archive,self.studio_tabs,self.mkv,self.recovery]:
            for box in page.findChildren(W.QHBoxLayout):
                widgets=[box.itemAt(i).widget() for i in range(box.count()) if box.itemAt(i).widget() is not None]
                if sum(isinstance(w,W.QPushButton) for w in widgets)<3:continue
                need=sum(w.minimumSizeHint().width() for w in widgets)+max(0,len(widgets)-1)*max(0,box.spacing())
                parent=box.parentWidget();available=parent.width()-40 if parent else self.width()-230
                box.setDirection(W.QBoxLayout.Direction.TopToBottom if available<need else W.QBoxLayout.Direction.LeftToRight)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'archive'):self.adapt_layouts()

    def show_installation_status(self):
        from ModernModuller import show_installation_status
        show_installation_status(self)

    def navigate(self,name):
        self.current_menu=name
        self.stack.setCurrentWidget(self.page_wrappers[name]); self.crumb.setText('Çalışma alanı   /   '+name)
        for key,b in self.nav.items(): b.setChecked(key==name)
        C.QTimer.singleShot(0,self.adapt_layouts)

    def dragEnterEvent(self,event):
        if self._task is None and event.mimeData().hasUrls():event.acceptProposedAction()

    def dropEvent(self,event):
        self.handle_dropped_paths([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]);event.acceptProposedAction()

    def handle_dropped_paths(self,paths):
        if self.current_menu=='Altyazı Stüdyosu' and self.studio_tabs.currentWidget() is self.pairing:
            self.pairing.add_paths(paths);return
        self.add_media_inputs(paths,'Arşiv Düzenleyici' if self.current_menu=='Arşiv Düzenleyici' else 'İsimlendirme',getattr(self,'media_recursive',True))

    def add_media_inputs(self,paths,destination,recursive=True):
        if self._task is not None:self.statusBar().showMessage('İşlem bitince dosyaları yeniden bırakın.',6000);return
        videos=[];subtitles=[];known=set()
        for value in paths:
            path=Path(value).resolve();key=str(path).casefold()
            if key in known or not path.exists():continue
            known.add(key)
            if path.is_dir() or path.suffix.lower() in {'.mkv','.mp4','.avi','.m4v','.ts','.wmv'}:videos.append(path)
            elif path.suffix.lower()=='.srt':subtitles.append(path)
        def add_result(result):
            target=self.archive if destination=='Arşiv Düzenleyici' else self.naming
            before=len(target.rows)
            if result['paths']:
                if destination=='Arşiv Düzenleyici':target.add_paths(result['paths'],input_folders=[path for path in videos if path.is_dir()])
                else:target.add_paths(result['paths'])
                self.navigate(destination)
            self.statusBar().showMessage(('Tarama durduruldu. ' if result['cancelled'] else '')+f'{len(target.rows)-before} video eklendi; aynı dosyalar tekrar eklenmedi.',9000)
            if result['warnings']:W.QMessageBox.warning(self,'Okunamayan klasör / dosyalar','\n'.join(result['warnings'][:20]))
            if subtitles and not result['cancelled']:self.open_review();self.review.begin_word(subtitles)
        if any(path.is_dir() for path in videos):
            from MedyaSecimi import collect_videos
            self.run_task(lambda cancel,progress:collect_videos(videos,recursive,cancel,progress),add_result)
        else:add_result(dict(paths=videos,warnings=[],cancelled=False))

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

    def open_review(self):
        self.navigate('Altyazı Stüdyosu');self.studio_tabs.setCurrentWidget(self.review)

    def files_moved(self,jobs):
        mapping={str(s.resolve()).casefold():t for s,t in jobs if s!=t}
        for page in [self.naming,self.archive]:
            for row in page.rows:
                target=mapping.get(str(row['path'].resolve()).casefold())
                if target is not None:row['path']=target
            page.refresh()

    def run_task(self,function,completed):
        if self._task is not None:
            self.statusBar().showMessage('Önce devam eden işlemi tamamlayın.',6000);return False
        from ModernModuller import Task
        worker=Task(function,self);self._task=worker;state={}
        self.stack.setEnabled(False)
        for b in self.nav.values():b.setEnabled(False)
        self.stop_button.show();self.stop_button.setEnabled(True)
        worker.progress.connect(lambda text:self.statusBar().showMessage(text))
        worker.result.connect(lambda result:state.update(result=result))
        worker.error.connect(lambda error:state.update(error=error))
        def finished():
            self._task=None;self.stack.setEnabled(True);self.stop_button.hide()
            for b in self.nav.values():b.setEnabled(True)
            worker.deleteLater()
            if 'error' in state:W.QMessageBox.warning(self,'İşlem tamamlanamadı',state['error'])
            else:
                self.statusBar().showMessage('Durduruldu; tamamlanan dosyaların sonuçları korundu.' if worker.cancel.is_set() else 'İşlem tamamlandı.',6000)
                try:completed(state.get('result'))
                except Exception as exc:W.QMessageBox.warning(self,'Sonuç görüntülenemedi',str(exc))
        worker.finished.connect(finished);worker.start();return True

    def stop_task(self):
        if self._task is not None:
            self._task.cancel.set();self.stop_button.setEnabled(False);self.statusBar().showMessage('Durdurma istendi; mevcut Word/MKV çağrısı tamamlanınca duracak.')

    def closeEvent(self,event):
        if getattr(getattr(self,'poster_panel',None),'busy',False):
            self.statusBar().showMessage('Poster işleminin tamamlanmasını bekleyin.',6000);event.ignore();return
        if self._task is not None:
            self.stop_task();event.ignore();return
        if not self.review.guard() or not self.review.persist(False):event.ignore();return
        if self.studio.is_dirty() and not self.confirm('MediAsist kapatılsın mı?','Altyazı Stüdyosu’nda kaydedilmemiş değişiklikler var.'): event.ignore(); return
        if self.studio.video_panel is not None:self.studio.video_panel.release()
        event.accept()

def configure_app(app):
    # Explicit font loading also keeps test renders identical to Windows.
    fonts=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    for filename in ['segoeui.ttf','segoeuib.ttf','seguisb.ttf','segoeuii.ttf','seguisym.ttf']:
        if (fonts/filename).is_file(): G.QFontDatabase.addApplicationFont(str(fonts/filename))
    app.setFont(G.QFont('Segoe UI',10))
    app.setStyle('Fusion');app.setProperty('mediasist_theme',None)
    from UygulamaAyarlari import load,apply_theme
    apply_theme(load()['theme'])

def main():
    app=W.QApplication.instance() or W.QApplication(sys.argv)
    configure_app(app)
    window=MainWindow()
    if window.preferences['window']=='Son boyutu hatırla' and window.preferences['last_maximized']:window.showMaximized()
    else:window.show()
    return app.exec()

if __name__=='__main__': sys.exit(main())
