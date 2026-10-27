"""Mixed file/folder selection and cancellable, duplicate-free media discovery."""
import os
import re
from pathlib import Path
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W
from ModernArayuz import label,button

EXTENSIONS={'.mkv','.mp4','.avi','.m4v','.ts','.wmv','.mov','.webm'}

def collect_videos(inputs,recursive=True,cancel=None,progress=None):
    videos=[];warnings=[];seen_files=set();seen_dirs=set()
    cancelled=lambda:cancel is not None and cancel.is_set()
    def add_file(path,automatic=False):
        if path.suffix.lower() not in EXTENSIONS:return
        if automatic and re.fullmatch(r'\..+\.[0-9a-f]{12}\.(?:temp|failed)\.mkv',path.name,re.I):return
        key=str(path.resolve()).casefold()
        if key not in seen_files:seen_files.add(key);videos.append(path.resolve())
    roots=[]
    for value in inputs:
        if cancelled():break
        try:
            path=Path(value).resolve()
            if path.is_dir():roots.append(path)
            elif path.is_file():add_file(path)
            else:warnings.append(str(path)+': dosya / klasör bulunamadı')
        except OSError as exc:warnings.append(str(value)+': '+str(exc))
    pending=list(reversed(roots))
    while pending and not cancelled():
        directory=pending.pop()
        try:
            key=str(directory.resolve()).casefold()
            if key in seen_dirs:continue
            seen_dirs.add(key)
            if progress:progress('Klasör taranıyor: '+str(directory))
            with os.scandir(directory) as entries:children=sorted(entries,key=lambda entry:entry.name.casefold())
            for entry in children:
                if cancelled():break
                path=Path(entry.path)
                try:
                    if entry.is_symlink() or (hasattr(path,'is_junction') and path.is_junction()):continue
                    if entry.is_dir(follow_symlinks=False):
                        if recursive:pending.append(path)
                    elif entry.is_file(follow_symlinks=False):add_file(path,True)
                except OSError as exc:warnings.append(str(path)+': '+str(exc))
        except OSError as exc:warnings.append(str(directory)+': '+str(exc))
    return dict(paths=sorted(videos,key=lambda path:str(path).casefold()),warnings=warnings,cancelled=cancelled())

class MediaPicker(W.QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.setWindowTitle('Dosya, klasör veya ZIP / RAR ekle');self.resize(960,680);self.paths=[]
        outer=W.QVBoxLayout(self);outer.setContentsMargins(24,24,24,24);outer.setSpacing(14)
        outer.addWidget(label('Dosya ve klasör seçin','section'));outer.addWidget(label('Birden fazla dosya ve klasörü Ctrl / Shift ile birlikte seçebilirsiniz. Klasöre çift tıklayarak içine girin.','muted',True))
        bar=W.QHBoxLayout();bar.addWidget(button('Üst klasör',self.up));self.address=W.QLineEdit();self.address.returnPressed.connect(lambda:self.navigate(self.address.text()));bar.addWidget(self.address,1);bar.addWidget(button('Git',lambda:self.navigate(self.address.text())));outer.addLayout(bar)
        model_type=getattr(W,'QFileSystemModel',None) or G.QFileSystemModel
        self.model=model_type(self);self.model.setFilter(C.QDir.Filter.AllDirs|C.QDir.Filter.Files|C.QDir.Filter.NoDotAndDotDot)
        self.model.setNameFilters(['*'+suffix for suffix in sorted(EXTENSIONS|{'.zip','.rar','.srt','.ass','.ssa','.vtt','.sub','.idx'})]+['*.r??']);self.model.setNameFilterDisables(False)
        self.tree=W.QTreeView();self.tree.setModel(self.model);self.tree.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows);self.tree.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection);self.tree.setExpandsOnDoubleClick(False);self.tree.doubleClicked.connect(self.activate)
        self.tree.setStyleSheet('QTreeView { background:white; border:1px solid #e1eaf0; border-radius:10px; } QTreeView::item { padding:6px; } QTreeView::item:selected { background:#e0f6f8; color:#143c54; }')
        self.tree.header().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch);self.tree.setColumnWidth(1,100);self.tree.setColumnWidth(2,130);self.tree.setColumnWidth(3,150);outer.addWidget(self.tree,1)
        self.recursive=W.QCheckBox('Seçilen klasörlerin alt klasörlerini de tara');self.recursive.setChecked(getattr(owner,'media_recursive',True));outer.addWidget(self.recursive)
        self.note=label('ZIP / RAR asılları korunur. Seçilen çalışma alanına uygun dosyalar listelenir.','muted',True);outer.addWidget(self.note)
        actions=W.QHBoxLayout();actions.addWidget(button('Bu klasörü ekle',self.choose_current));actions.addStretch();actions.addWidget(button('Vazgeç',self.reject));actions.addWidget(button('Seçilenleri ekle',self.choose_selected,'primary'));outer.addLayout(actions)
        default=getattr(owner,'last_media_folder','') or C.QStandardPaths.writableLocation(C.QStandardPaths.StandardLocation.DesktopLocation)
        self.navigate(default if Path(default).is_dir() else str(Path.cwd()))
    def navigate(self,value):
        path=Path(value).expanduser()
        if not path.is_dir():self.note.setText('Geçerli bir klasör yolu girin.');return
        self.directory=path.resolve();self.address.setText(str(self.directory));self.model.setRootPath(str(self.directory));self.tree.setRootIndex(self.model.index(str(self.directory)));self.tree.clearSelection()
    def up(self):self.navigate(self.directory.parent)
    def activate(self,index):
        path=Path(self.model.filePath(index))
        if path.is_dir():self.navigate(path)
        elif __import__('IceriAktarma').is_archive(path) or path.suffix.lower() in EXTENSIONS|{'.zip','.rar','.srt','.ass','.ssa','.vtt','.sub','.idx'}:self.paths=[path];self.accept()
    def selected_inputs(self):return [Path(self.model.filePath(index)) for index in self.tree.selectionModel().selectedRows(0)]
    def choose_selected(self):
        paths=self.selected_inputs()
        if not paths:self.note.setText('Listeden en az bir dosya veya klasör seçin.');return
        self.paths=paths;self.accept()
    def choose_current(self):self.paths=[self.directory];self.accept()

def choose_media(owner,destination,studio_page=None):
    dialog=MediaPicker(owner)
    if dialog.exec()!=W.QDialog.DialogCode.Accepted:dialog.deleteLater();return
    owner.media_recursive=dialog.recursive.isChecked();owner.last_media_folder=str(dialog.directory)
    paths=list(dialog.paths);dialog.deleteLater()
    if studio_page is not None:owner.add_media_inputs(paths,destination,owner.media_recursive,studio_page=studio_page)
    else:owner.add_media_inputs(paths,destination,owner.media_recursive)
