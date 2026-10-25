from pathlib import Path
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W
from PanelWidgets import W
from ModernArayuz import label,button,table
from PosterMotoru import search,download_poster,install,restore,save_token,load_token
from Yollar import ANA_KLASOR
KEYFILE=ANA_KLASOR/'Ayarlar'/'tmdb.dpapi'

class PosterDialog(W.QDialog):
    def __init__(self,page,folders):
        super().__init__(page);self.page=page;self.owner=page.owner;self.results=[];self.poster=None;self.chosen=None;self.busy=False;self.autosearch=False
        self.setWindowTitle('Posterli klasör simgeleri');self.resize(1100,780)
        outer=W.QVBoxLayout(self);outer.setContentsMargins(24,24,24,24);outer.setSpacing(12)
        outer.addWidget(label('Posterli klasör simgeleri','title'));outer.addWidget(label('Seçilen kaynak veya hedef klasöre uygulanır; video dosyaları taşınmaz. Her dizi/film için sonucu ve posteri doğrulayın.','muted',True))
        credentials=W.QVBoxLayout();self.key=W.QLineEdit(load_token(KEYFILE));self.key.setEchoMode(W.QLineEdit.EchoMode.Password);self.key.setPlaceholderText('TMDB API anahtarı veya API okuma erişim belirteci');credentials.addWidget(self.key,1);credentials.addWidget(button('Anahtarı bu Windows hesabında sakla',self.store));outer.addLayout(credentials)
        self.targets=W.QComboBox();self.folders=[]
        for folder in folders:
            folder=Path(folder).resolve()
            if folder not in self.folders:self.folders.append(folder);self.targets.addItem(str(folder))
        targetbar=W.QHBoxLayout();targetbar.addWidget(label('Simge uygulanacak klasör','muted'));targetbar.addWidget(self.targets,1);targetbar.addWidget(button('Başka klasör ekle',self.add_folder));outer.addLayout(targetbar)
        querybar=W.QHBoxLayout();self.kind=W.QComboBox();self.kind.addItems(['Dizi','Film']);self.query=W.QLineEdit();self.query.setPlaceholderText('Dizi veya film adı');self.year=W.QLineEdit();self.year.setMaximumWidth(90);self.year.setPlaceholderText('Yıl');self.year.setMaxLength(4);querybar.addWidget(self.kind);querybar.addWidget(self.query,1);querybar.addWidget(self.year);querybar.addWidget(button('TMDB’de bul',self.find,'primary'));outer.addLayout(querybar)
        body=W.QHBoxLayout();self.grid=table(['DİZİ / FİLM','YIL','ÖZET']);self.grid.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch);self.grid.horizontalHeader().setSectionResizeMode(2,W.QHeaderView.ResizeMode.Stretch);self.grid.setColumnWidth(1,70);self.grid.currentCellChanged.connect(self.select);body.addWidget(self.grid,1);self.preview=label('Bir sonuç seçin.','muted');self.preview.setFixedSize(240,340);self.preview.setAlignment(C.Qt.AlignmentFlag.AlignCenter);body.addWidget(self.preview);outer.addLayout(body,1)
        self.note=label('TMDB bağlantısı için anahtar girin. Anahtar GitHub’a gönderilmez.','muted',True);outer.addWidget(self.note)
        outer.addWidget(label('This product uses the TMDB API but is not endorsed or certified by TMDB.','muted',True))
        actions=W.QHBoxLayout();actions.addWidget(button('Bu klasörün simgesini geri al',self.undo));actions.addStretch();self.apply_button=button('Posteri klasör simgesi yap',self.apply,'primary');self.apply_button.setEnabled(False);actions.addWidget(self.apply_button);actions.addWidget(button('Arşive dön',self.reject));outer.addLayout(actions)
        self.targets.currentIndexChanged.connect(self.target_changed);self.target_changed()
    def store(self):
        if not self.key.text().strip():return
        try:save_token(KEYFILE,self.key.text().strip());self.note.setText('Anahtar bu Windows hesabı için şifrelenerek saklandı.')
        except Exception:W.QMessageBox.warning(self,'Anahtar saklanamadı','Windows korumalı saklama kullanılamadı. Anahtarı bu oturumda kullanabilirsiniz.')
    def add_folder(self):
        value=W.QFileDialog.getExistingDirectory(self,'Simge uygulanacak mevcut klasör')
        if value and value not in [str(p) for p in self.folders]:self.folders.append(Path(value));self.targets.addItem(value);self.targets.setCurrentIndex(self.targets.count()-1)
    def target_changed(self,*args):
        from Profiller import metadata
        self.results=[];self.grid.setRowCount(0);self.poster=None;self.chosen=None;self.apply_button.setEnabled(False);self.preview.clear()
        index=self.targets.currentIndex()
        if index<0:return
        folder=self.folders[index];name=folder.name
        import re
        name=re.sub(r'(?i)(?:^|[ ._-])S\d{1,2}(?=[ ._(]|$)',' ',name)
        data=metadata(name+'.mkv','Dizi');self.query.setText(data['title'] or name);self.year.setText(data['year'])
        if self.autosearch:C.QTimer.singleShot(0,self.auto_find)
    def task(self,fn,done):
        if self.busy:return
        self.busy=True;self.setEnabled(False)
        from ModernModuller import Task
        self.worker=Task(fn,self);state={}
        self.worker.result.connect(lambda value:state.update(result=value));self.worker.error.connect(lambda value:state.update(error=value))
        def finish():
            self.busy=False;self.setEnabled(True);self.worker.deleteLater();self.worker=None
            if 'error' in state:W.QMessageBox.warning(self,'Poster işlemi',state['error'])
            else:done(state.get('result'))
        self.worker.finished.connect(finish);self.worker.start()
    def reject(self):
        if self.busy:return
        if getattr(self,'embedded',False):self.owner.navigate('Arşiv Düzenleyici')
        else:super().reject()
    def closeEvent(self,event):
        if self.busy:event.ignore()
        else:super().closeEvent(event)
    def find(self):
        token=self.key.text().strip();query=self.query.text().strip();kind=self.kind.currentText();year=self.year.text()
        if not token or not query:W.QMessageBox.information(self,'TMDB','Anahtarı ve arama adını girin.');return
        self.poster=None;self.chosen=None;self.apply_button.setEnabled(False);self.preview.clear()
        def done(results):
            self.results=results;self.grid.setRowCount(0);self.grid.setRowCount(len(results))
            for i,r in enumerate(results):
                for j,value in enumerate([r.get('name') or r.get('title'),(r.get('first_air_date') or r.get('release_date') or '')[:4],r.get('overview') or 'Özet yok']):
                    item=W.QTableWidgetItem(value);item.setToolTip(value);self.grid.setItem(i,j,item)
            self.note.setText(f'{len(results)} sonuç. Doğru yapımı seçip posteri doğrulayın.');self.searched_kind=kind
            if len(results)==1:self.grid.setCurrentCell(0,0)
        self.task(lambda cancel,progress:search(query,kind,token,year),done)
    def select(self,row,*args):
        self.poster=None;self.chosen=None;self.apply_button.setEnabled(False);self.preview.clear()
        if not 0<=row<len(self.results):return
        selected=dict(self.results[row]);path=selected.get('poster_path')
        if not path:self.note.setText('Bu yapım için poster bulunamadı.');return
        def done(data):
            pix=G.QPixmap();pix.loadFromData(data)
            if pix.isNull():self.note.setText('Poster görüntüsü okunamadı.');return
            self.poster=data;self.chosen=selected;self.preview.setPixmap(pix.scaled(230,330,C.Qt.AspectRatioMode.KeepAspectRatio,C.Qt.TransformationMode.SmoothTransformation));self.apply_button.setEnabled(True);self.note.setText('Poster hazır. Klasör yolunu ve yapımı kontrol edin.')
        self.task(lambda cancel,progress:download_poster(path),done)
    def auto_find(self):
        if self.key.text().strip() and self.targets.count():self.find()
    def apply(self):
        index=self.targets.currentIndex()
        if index<0 or not self.poster or not self.chosen:return
        folder=self.folders[index];name=self.chosen.get('name') or self.chosen.get('title')
        if W.QMessageBox.question(self,'Klasör simgesi uygulansın mı?',str(folder)+'\n\n'+str(name)+' posterinden simge oluşturulacak. Klasör yoksa oluşturulur. Mevcut desktop.ini yedeklenir. Video dosyaları değişmez.',W.QMessageBox.StandardButton.Yes|W.QMessageBox.StandardButton.No,W.QMessageBox.StandardButton.No)!=W.QMessageBox.StandardButton.Yes:return
        try:
            folder.mkdir(parents=True,exist_ok=True)
            install(folder,self.poster,dict(tmdb_id=self.chosen['id'],title=name));self.note.setText('Klasör simgesi uygulandı. Explorer’da görünmesi için klasörü yenileyebilirsiniz.')
        except Exception as exc:W.QMessageBox.warning(self,'Simge uygulanamadı',str(exc))
    def undo(self):
        index=self.targets.currentIndex()
        if index<0:return
        folder=self.folders[index]
        if not (folder/'.mediasist-poster.json').is_file():W.QMessageBox.information(self,'Geri alma','Bu klasörde MediAsist tarafından kaydedilmiş bir simge yok.');return
        if W.QMessageBox.question(self,'Simge geri alınsın mı?',str(folder)+'\nÖnceki klasör simgesi ve ayarları geri yüklenecek.',W.QMessageBox.StandardButton.Yes|W.QMessageBox.StandardButton.No,W.QMessageBox.StandardButton.No)!=W.QMessageBox.StandardButton.Yes:return
        try:restore(folder);self.note.setText('Önceki klasör simgesi geri yüklendi.')
        except Exception as exc:W.QMessageBox.warning(self,'Geri alınamadı',str(exc))

def main_media_folder(folder,title=''):
    """Ascend season folders only when the parent identifies the same title."""
    import re
    folder=Path(folder)
    season=re.compile(r'(?i)(?:^|[ ._-])(?:S\d{1,3}|Season[ ._-]*\d{1,3}|Sezon[ ._-]*\d{1,3})(?=[ ._(–—-]|$)')
    def normalized(value):
        value=re.sub(r'\([^)]*\)|\[[^]]*\]','',value)
        return re.sub(r'[^\w]','',value.casefold())
    while season.search(folder.name):
        base=normalized(season.sub(' ',folder.name));parent=folder.parent
        names={normalized(title),base}-{''}
        if parent==folder or normalized(parent.name) not in names:break
        folder=parent
    return folder

def poster_folders(page):
    primary=[];optional=[]
    for row in page.rows:
        if not row['checked']:continue
        target=row.get('target');planned=[]
        if target is not None:
            root=page.destination_root or row['base']
            try:
                relative=target.relative_to(root)
                if len(relative.parts)>1:planned.append(root/relative.parts[0])
            except ValueError:pass
            planned.append(target.parent)
        candidates=planned+[row['path'].parent]
        title=row.get('data',{}).get('title','')
        main=main_media_folder(candidates[0],title)
        if main not in primary:primary.append(main)
        for folder in candidates:
            if folder not in optional:optional.append(folder)
    return primary+[folder for folder in optional if folder not in primary]

def open_posters(page,automatic=False):
    owner=page.owner
    old=getattr(owner,'poster_panel',None)
    if old is not None and old.busy:
        owner.stack.setCurrentWidget(owner.poster_scroll);return
    if old is not None:
        owner.stack.removeWidget(owner.poster_scroll);owner.poster_scroll.deleteLater()
    panel=PosterDialog(page,poster_folders(page));panel.autosearch=automatic;panel.embedded=True
    panel.setParent(owner.stack);panel.setWindowFlags(C.Qt.WindowType.Widget);panel.setObjectName('workspace')
    scroll=W.QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(panel)
    owner.poster_panel=panel;owner.poster_scroll=scroll;owner.stack.addWidget(scroll);owner.stack.setCurrentWidget(scroll)
    owner.crumb.setText('Çalışma alanı / Arşiv Düzenleyici / Poster')
    if automatic:C.QTimer.singleShot(0,panel.auto_find)
