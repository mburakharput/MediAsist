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
        outer.addWidget(label('Adlandırma yönünü seçin. Altyazılar her iki yönde de videonun klasörüne gider. ZIP / RAR asılları korunur.','muted',True))
        direction=W.QHBoxLayout();direction.addWidget(label('Eşleştirme yönü','section'));self.direction=W.QComboBox();self.direction.addItems(['Altyazı videonun adını alsın','Video altyazının adını alsın']);direction.addWidget(self.direction,1);outer.addLayout(direction)
        bar=W.QHBoxLayout()
        for text,fn in [('Video ekle',lambda:self.add_files(True)),('Altyazı ekle',lambda:self.add_files(False)),('Klasör ekle',self.add_folder),('Sezon denetimi',self.season_audit),('Listeleri temizle',self.clear)]:bar.addWidget(button(text,fn))
        bar.addStretch();outer.addLayout(bar)
        split=W.QSplitter(C.Qt.Orientation.Horizontal);self.pair_split=split;split.setChildrenCollapsible(False)
        f,fl=card();fl.addWidget(label('Videolar','section'));self.media=W.QListWidget();fl.addWidget(self.media);split.addWidget(f)
        f,fl=card();fl.addWidget(label('Altyazılar ve canlı ad önizlemesi','section'));self.grid=table(['SEÇ','ALTYAZI','EŞLEŞEN VİDEO','KAYDEDİLECEĞİ YER','DURUM']);self.grid.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch);self.grid.horizontalHeader().setSectionResizeMode(3,W.QHeaderView.ResizeMode.Stretch);self.grid.setColumnWidth(0,45);self.grid.setColumnWidth(4,210);fl.addWidget(self.grid);split.addWidget(f);split.setStretchFactor(0,1);split.setStretchFactor(1,1);split.setSizes([600,600]);outer.addWidget(split,1)
        options=W.QHBoxLayout()
        self.tags=W.QCheckBox('Dil etiketini koru')
        self.forced=W.QCheckBox('Forced etiketini koru')
        self.sdh=W.QCheckBox('SDH / CC etiketini koru')
        for control in (self.tags,self.forced,self.sdh):
            control.setChecked(True);control.toggled.connect(self.refresh);options.addWidget(control)
        options.addStretch();outer.addLayout(options);self.direction.currentIndexChanged.connect(self.refresh)
        matchbar=ActionGrid([button('Elle eşleştir',self.manual_pair),button('Otomatik eşleştir',self.automatic),button('Tümünü seç / kaldır',self.toggle),button('Onayla ve uygula',self.apply,'primary',tooltip='Seçilen yönde adlandırır; altyazıları videoların yanına taşır. Önce son işlem planını gösterir.')],columns=2);self.match_actions=matchbar;fl.addLayout(matchbar)
        outer.addWidget(label('Video kendi klasöründe kalır; altyazı yanına kaydedilir. Mevcut dosyaların üzerine yazılmaz.','muted',True))
        self.note=label('Dosyaları veya klasörleri bu alana sürükleyebilirsiniz. Belirsiz eşleşmeler uygulanmaz.','muted',True);outer.addWidget(self.note)
    def season_audit(self):
        """Mevcut arka plan görev altyapısı üzerinden salt okunur sezon taraması."""
        if getattr(self.owner, '_task', None) is not None:
            W.QMessageBox.information(self, 'İşlem devam ediyor',
                'Önce devam eden işlemi bitirin veya Durdur düğmesine basın.')
            return
        folder = W.QFileDialog.getExistingDirectory(self, 'Denetlenecek sezon klasörü')
        if not folder:
            return
        from SezonAltyaziDenetimi import analyze_season
        def completed(result):
            from SezonDenetimPaneli import SezonDenetimPaneli
            self._season_report_panel = SezonDenetimPaneli(self.owner, result)
            self._season_report_panel.show()
            self._season_report_panel.raise_()
        self.owner.run_task(lambda cancel, progress: analyze_season(folder, cancel, progress), completed)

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
        for control in (self.tags,self.forced,self.sdh):control.setEnabled(self.direction.currentIndex()==0)
        self.rows=plan(self.videos,self.subtitles,self.manual,self.tags.isChecked(),rename_video=self.direction.currentIndex()==1,preserve_forced=self.forced.isChecked(),preserve_sdh=self.sdh.isChecked())
        matched={r['video'] for r in self.rows if r['video'] and r['target'] and not r.get('blocked')}
        self.unmatched_videos=[v for v in self.videos if v not in matched]
        self.media.clear()
        for v in self.videos:
            missing=v in self.unmatched_videos
            item=W.QListWidgetItem(('⚠ ' if missing else '')+v.name)
            item.setToolTip(str(v)+('\nEşleşen altyazı yok; dosyayı ekleyin veya elle eşleştirin.' if missing else ''))
            self.media.addItem(item)
        self.grid.setRowCount(len(self.rows))
        for i,r in enumerate(self.rows):
            check=W.QTableWidgetItem();check.setFlags(C.Qt.ItemFlag.ItemIsEnabled|C.Qt.ItemFlag.ItemIsUserCheckable);check.setCheckState(C.Qt.CheckState.Checked if r['target'] and not r.get('blocked') else C.Qt.CheckState.Unchecked);self.grid.setItem(i,0,check)
            for col,value in enumerate([r['source'],r['video'],r['target'],r['state']],1):
                item=W.QTableWidgetItem(str(value) if col==3 and isinstance(value,Path) else value.name if isinstance(value,Path) else str(value or '—'));item.setToolTip(chr(10).join(str(s)+' → '+str(t) for s,t in r['jobs']) if col==3 else str(value or ''));self.grid.setItem(i,col,item)
        summary=f'{len(self.videos)} video · {len(self.subtitles)} altyazı.'
        if self.unmatched_videos:
            summary+='\n'+str(len(self.unmatched_videos))+' videonun eşleşen altyazısı yok: '+', '.join(v.name for v in self.unmatched_videos[:5])
            if len(self.unmatched_videos)>5:summary+='…'
        unpaired=[r for r in self.rows if not r['video']]
        if unpaired:summary+='\n'+str(len(unpaired))+' altyazının eşleşen videosu yok veya eşleşmesi belirsiz.'
        self.note.setText(summary)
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
        if self.unmatched_videos and not self.owner.confirm('Eksik veya eşleşmemiş altyazı',
                str(len(self.unmatched_videos))+' videonun eşleşen altyazısı yok. Yalnız seçilen eşleşmelerle devam edilsin mi?'):return
        jobs=[job for r in selected for job in r['jobs']]
        errors=validate(jobs)
        if errors:W.QMessageBox.warning(self,'Çakışma',chr(10).join(errors));return
        if not self.owner.show_plan('Video–altyazı eşleştirmesini uygula · '+str(len(jobs))+' dosya',jobs,True):return
        try:
            def done(result):
                moved=set(result['moved']);mapping=dict(result['moved'])
                completed={r['source'] for r in selected if all(s==t or (s,t) in moved for s,t in r['jobs'])}
                self.subtitles=[p for p in self.subtitles if p not in completed]
                self.videos=[mapping.get(p,p) for p in self.videos];self.refresh()
            self.owner.run_file_jobs(jobs,done)
        except Exception as exc:W.QMessageBox.warning(self,'İşlem durduruldu',str(exc));self.refresh()
