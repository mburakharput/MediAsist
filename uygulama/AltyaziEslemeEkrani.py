from pathlib import Path
from PySide6 import QtCore as C, QtWidgets as W
from PanelWidgets import W
from ModernArayuz import label,button,card,table,ActionGrid
from AltyaziEsleme import VIDEO,SUB,plan
from Profiller import execute,validate
from Yollar import RAPOR_KLASORU

class PairPage(W.QWidget):
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.videos=[];self.subtitles=[];self.manual={};self.rows=[];self.setAcceptDrops(True)
        outer=W.QVBoxLayout(self);outer.setContentsMargins(0,16,0,0);outer.setSpacing(14)
        outer.addWidget(label('Video–altyazı eşleştir','title'))
        outer.addWidget(label('Videoların adları korunur. Altyazılar videonun klasörüne, videoyla aynı adla taşınır. ZIP / RAR asılları korunur. E01, S01E01 ve 1x01 tanınır.','muted',True))
        bar=W.QHBoxLayout()
        for text,fn in [('Video ekle',lambda:self.add_files(True)),('Altyazı ekle',lambda:self.add_files(False)),('Klasör ekle',self.add_folder),('Listeleri temizle',self.clear)]:bar.addWidget(button(text,fn))
        bar.addStretch();outer.addLayout(bar)
        split=W.QSplitter(C.Qt.Orientation.Horizontal)
        f,fl=card();fl.addWidget(label('Videolar','section'));self.media=W.QListWidget();fl.addWidget(self.media);split.addWidget(f)
        f,fl=card();fl.addWidget(label('Altyazılar ve canlı ad önizlemesi','section'));self.grid=table(['SEÇ','ALTYAZI','EŞLEŞEN VİDEO','KAYDEDİLECEĞİ YER','DURUM']);self.grid.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch);self.grid.horizontalHeader().setSectionResizeMode(3,W.QHeaderView.ResizeMode.Stretch);self.grid.setColumnWidth(0,45);self.grid.setColumnWidth(4,210);fl.addWidget(self.grid);split.addWidget(f);split.setSizes([300,900]);outer.addWidget(split,1)
        self.tags=W.QCheckBox('Dil / forced / SDH etiketlerini koru (ör. .tr.forced.srt)');self.tags.setChecked(True);self.tags.toggled.connect(self.refresh);outer.addWidget(self.tags)
        matchbar=ActionGrid([button('Seçili satırı elle eşleştir',self.manual_pair),button('Otomatik eşleştirmeye dön',self.automatic),button('Tümünü seç / kaldır',self.toggle),button('Onayla ve uygula',self.apply,'primary',tooltip='İşaretli altyazıları eşleşen videoların klasörüne, videoların adıyla taşır. Önce son işlem planını gösterir.')]);fl.addLayout(matchbar)
        outer.addWidget(label('Videoların adı korunur; altyazılar videonun yanına kaydedilir. Mevcut dosyaların üzerine yazılmaz.','muted',True))
        self.note=label('Dosyaları veya klasörleri bu alana sürükleyebilirsiniz. Belirsiz eşleşmeler uygulanmaz.','muted',True);outer.addWidget(self.note)
    def add_files(self,video):
        ext=VIDEO if video else SUB|{'.zip','.rar','.r??'}
        paths,_=W.QFileDialog.getOpenFileNames(self,'Videolar' if video else 'Altyazılar','','Dosyalar ('+' '.join('*'+x for x in sorted(ext))+')')
        if paths:self.owner.add_media_inputs(paths,'Altyazı Stüdyosu')
    def add_folder(self):
        path=W.QFileDialog.getExistingDirectory(self,'Video ve altyazı klasörü')
        if path:self.owner.add_media_inputs([path],'Altyazı Stüdyosu')
    def add_paths(self,paths):
        try:
            found=[]
            import os
            for value in paths:
                p=Path(value)
                if p.is_dir():
                    for root,dirs,files in os.walk(p,followlinks=False):
                        dirs[:]=[d for d in dirs if not (Path(root)/d).is_symlink() and not (hasattr(Path(root)/d,'is_junction') and (Path(root)/d).is_junction())]
                        found.extend(Path(root)/name for name in files)
                else:found.append(p)
            for p in found:
                if not p.is_file():continue
                bucket=self.videos if p.suffix.lower() in VIDEO else self.subtitles if p.suffix.lower() in SUB else None
                if bucket is not None and str(p.resolve()).casefold() not in {str(x.resolve()).casefold() for x in bucket}:bucket.append(p.resolve())
            self.videos.sort(key=lambda p:str(p).casefold());self.subtitles.sort(key=lambda p:str(p).casefold());self.refresh()
        except Exception as exc:W.QMessageBox.warning(self,'Dosyalar eklenemedi',str(exc))
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():event.acceptProposedAction()
    def dropEvent(self,event):
        self.owner.add_media_inputs([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()],'Altyazı Stüdyosu');event.acceptProposedAction()
    def clear(self):
        self.videos=[];self.subtitles=[];self.manual={};self.refresh()
        from IceriAktarma import cleanup_unused_staging
        cleanup_unused_staging(self.owner)
    def automatic(self):self.manual={};self.refresh()
    def refresh(self):
        self.media.clear()
        for v in self.videos:
            item=W.QListWidgetItem(v.name);item.setToolTip(str(v));self.media.addItem(item)
        self.rows=plan(self.videos,self.subtitles,self.manual,self.tags.isChecked());self.grid.setRowCount(len(self.rows))
        for i,r in enumerate(self.rows):
            check=W.QTableWidgetItem();check.setFlags(C.Qt.ItemFlag.ItemIsEnabled|C.Qt.ItemFlag.ItemIsUserCheckable);check.setCheckState(C.Qt.CheckState.Checked if r['target'] and not r.get('blocked') else C.Qt.CheckState.Unchecked);self.grid.setItem(i,0,check)
            for col,value in enumerate([r['source'],r['video'],r['target'],r['state']],1):
                item=W.QTableWidgetItem(str(value) if col==3 and isinstance(value,Path) else value.name if isinstance(value,Path) else str(value or '—'));item.setToolTip(str(value or ''));self.grid.setItem(i,col,item)
        self.note.setText(f'{len(self.videos)} video · {len(self.subtitles)} altyazı. Altyazılar eşleşen videoların klasörüne taşınacak; hedefleri kontrol edin.')
    def manual_pair(self):
        row=self.grid.currentRow()
        if row<0 or not self.videos:return
        names=[str(v) for v in self.videos];value,ok=W.QInputDialog.getItem(self,'Elle eşleştir',self.rows[row]['source'].name+' için video:',names,0,False)
        if ok:self.manual[str(self.rows[row]['source'])]=value;self.refresh()
    def toggle(self):
        checked=any(self.grid.item(i,0).checkState()!=C.Qt.CheckState.Checked for i,r in enumerate(self.rows) if r['target'] and not r.get('blocked'))
        for i,r in enumerate(self.rows):
            if r['target'] and not r.get('blocked'):self.grid.item(i,0).setCheckState(C.Qt.CheckState.Checked if checked else C.Qt.CheckState.Unchecked)
    def apply(self):
        selected=[r for i,r in enumerate(self.rows) if self.grid.item(i,0).checkState()==C.Qt.CheckState.Checked]
        if not selected:return
        if any(not r['target'] or r.get('blocked') for r in selected):W.QMessageBox.warning(self,'Eşleştirme gerekli','İşaretli belirsiz veya çakışan satırları düzeltin.');return
        jobs=[(r['source'],r['target']) for r in selected]
        errors=validate(jobs)
        if errors:W.QMessageBox.warning(self,'Çakışma',chr(10).join(errors));return
        if not self.owner.show_plan('Altyazıları videoların yanına taşı · '+str(len(jobs))+' dosya',jobs,True):return
        try:
            def done(result):
                completed={s for s,t in result['moved']}
                self.subtitles=[p for p in self.subtitles if p not in completed];self.refresh()
            self.owner.run_file_jobs(jobs,done)
        except Exception as exc:W.QMessageBox.warning(self,'İşlem durduruldu',str(exc));self.refresh()
