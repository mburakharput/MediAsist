"""Qt controls for V24 tools. No Tk windows or companion applications."""
import copy
import json
import re
import threading
from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from ModernArayuz import label,button,card,table,combo,BASE
from IslemUyarlari import install_manual_rules,accept_sentence,inspect_word_files,mkv_scan,mkv_clean

class Task(C.QThread):
    result=C.Signal(object); error=C.Signal(str); progress=C.Signal(str)
    def __init__(self,function,parent=None):
        super().__init__(parent); self.function=function; self.cancel=threading.Event()
    def run(self):
        try: self.result.emit(self.function(self.cancel,self.progress.emit))
        except Exception as exc: self.error.emit(str(exc).replace('BASLAT.cmd','MediAsist.cmd'))

def installation_checks():
    """Read-only availability checks; do not start Word or install anything."""
    import sys
    import struct
    import shutil
    import importlib.util
    rows=[]
    rows.append(('Windows / Python', 'Hazır' if sys.platform=='win32' and struct.calcsize('P')==8 and sys.version_info>=(3,10) else 'Kontrol gerekli',
                 'Uygulamayı çalıştırma', 'Windows ve 64 bit Python 3.10 veya üstü kullanın.', sys.executable))
    for name,usage,help_text in [
        ('ffprobe','Video bilgilerini okuma','FFmpeg kurun; ffprobe komutunu PATH üzerinden erişilebilir yapın.'),
        ('mkvmerge','MKV tarama ve parça düzenleme','MKVToolNix kurun; mkvmerge komutunu PATH üzerinden erişilebilir yapın.'),
        ('mkvpropedit','MKV iç başlıklarını eşitleme','MKVToolNix kurun; mkvpropedit komutunu PATH üzerinden erişilebilir yapın.')]:
        path=shutil.which(name)
        if not path and name in ('mkvmerge','mkvpropedit'):
            path=next((str(folder/(name+'.exe')) for folder in [Path(r'C:\Program Files\MKVToolNix'),Path(r'C:\Program Files (x86)\MKVToolNix')] if (folder/(name+'.exe')).is_file()),None)
        rows.append((name,'Bulundu' if path else 'Bulunamadı',usage,'Hazır' if path else help_text,path or ''))
    try:bridge=importlib.util.find_spec('win32com.client') is not None
    except (ImportError,ValueError):bridge=False
    rows.append(('Word bağlantı paketi','Bulundu' if bridge else 'Eksik','Word ile Türkçe denetim',
                 'Bağlantı testiyle doğrulayın.' if bridge else 'Bu Python için: python -m pip install pywin32',''))
    registered=False
    if sys.platform=='win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,r'Word.Application\CLSID'):registered=True
        except OSError:pass
    rows.append(('Microsoft Word / Türkçe sözlük','Bağlantı testi gerekli' if registered else 'Word kaydı bulunamadı',
                 'Word ile Türkçe denetim','Masaüstü Word ve Türkçe yazım sözlüğünü Word bağlantısını dene ile doğrulayın.',''))
    try:video=importlib.util.find_spec('PySide6.QtMultimedia') is not None
    except (ImportError,ValueError):video=False
    rows.append(('Video önizleme','Bileşen bulundu' if video else 'Bileşen eksik','Altyazı videosunu oynatma',
                 'Oynatma, seçtiğiniz videoyla doğrulanır.' if video else 'Proje klasöründe: python -m pip install -r requirements.txt',''))
    return rows

def show_installation_status(owner):
    dialog=W.QDialog(owner);dialog.setWindowTitle('Kurulum durumu');dialog.resize(1050,620)
    layout=W.QVBoxLayout(dialog);layout.setContentsMargins(24,24,24,24);layout.setSpacing(16)
    layout.addWidget(label('Kurulum durumu','section'))
    layout.addWidget(label('Bulundu bilgisi aracın erişilebilir olduğunu gösterir. Word ve video oynatma ayrıca denenir.','muted',True))
    view=table(['Bileşen','Durum','Kullanıldığı yer','Yapılacak']);view.setWordWrap(True);layout.addWidget(view,1)
    def refresh():
        rows=installation_checks();view.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,text in enumerate(row[:4]):
                item=W.QTableWidgetItem(text);item.setToolTip(row[4] or text);view.setItem(i,j,item)
        view.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch);view.resizeRowsToContents()
    refresh()
    bar=W.QHBoxLayout();bar.addWidget(button('Yeniden kontrol et',refresh))
    def word_test():
        dialog.accept();owner.open_review();owner.review.diagnose()
    bar.addWidget(button('Word bağlantısını dene',word_test));bar.addStretch();bar.addWidget(button('Kapat',dialog.accept,'primary'));layout.addLayout(bar)
    dialog.exec()

class ArchivePage(W.QWidget):
    """Folder-only workflow. Original media and companion filenames survive."""
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.rows=[];self.updating=False;self.extras={};self.destination_root=None
        layout=W.QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(20)
        head=W.QHBoxLayout();titles=W.QVBoxLayout();titles.addWidget(label('Arşiv düzenleyici','title'));titles.addWidget(label('Dosya adlarını koruyarak dizi ve sezon klasörlerinizi düzenleyin.','muted'));head.addLayout(titles);head.addStretch();head.addWidget(button('Klasörden video ekle',self.add_folder));head.addWidget(button('+ Dosya ekle',self.add,'primary'));layout.addLayout(head)
        body=W.QHBoxLayout();body.setSpacing(20);layout.addLayout(body,1);left=W.QVBoxLayout();left.setSpacing(18);body.addLayout(left,1)
        f,fl=card();left.addWidget(f,3);bar=W.QHBoxLayout();bar.addWidget(label('Taşınacak dosyalar','section'));bar.addStretch();bar.addWidget(button('Tümünü seç / kaldır',self.toggle_all));fl.addLayout(bar)
        self.grid=table(['','DOSYA ADI · KORUNUR','HEDEF KLASÖR','DURUM']);self.grid.setColumnWidth(0,40);self.grid.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch);self.grid.horizontalHeader().setSectionResizeMode(2,W.QHeaderView.ResizeMode.Stretch);self.grid.setMinimumHeight(180);self.grid.itemChanged.connect(self.checked);self.grid.cellDoubleClicked.connect(lambda row,col:self.edit_row(row));fl.addWidget(self.grid)
        actions=W.QHBoxLayout();actions.addWidget(button('Dizi / sezon bilgisi',self.edit_selected));actions.addWidget(button('İşaretlileri listeden çıkar',self.remove));actions.addStretch();fl.addLayout(actions)
        f,fl=card('preview');left.addWidget(f,2);fl.addWidget(label('CANLI KLASÖR AĞACI','eyebrow'));self.tree=W.QTreeWidget();self.tree.setHeaderHidden(True);self.tree.setStyleSheet('QTreeWidget {background:transparent;border:none;} QTreeWidget::item {padding:5px;}');fl.addWidget(self.tree,1)
        right,rl=card();right.setFixedWidth(310);body.addWidget(right);rl.setSpacing(10);rl.addWidget(label('Klasörleme profili','section'))
        from Profiller import FOLDERS
        self.folder=combo(FOLDERS,self.refresh);self.folder.setCurrentText('Özel Arşiv Formatım');rl.addWidget(self.folder)
        self.folder_help=label('','muted',True);rl.addWidget(self.folder_help)
        rl.addWidget(label('Hedef klasör','section'));self.destination_text=W.QLineEdit();self.destination_text.setReadOnly(True);self.destination_text.setPlaceholderText('Eklenen klasörün yanı (otomatik)');self.destination_text.setToolTip('Klasör eklerseniz yeni düzen yanında kurulur. Tek tek dosya eklerseniz dosyanın bulunduğu klasör kök alınır.');rl.addWidget(self.destination_text)
        targetbar=W.QHBoxLayout();targetbar.addWidget(button('Hedef seç',self.choose_destination));targetbar.addWidget(button('Otomatik',self.clear_destination));rl.addLayout(targetbar)
        rl.addWidget(label('Ortak profil adı','muted'));self.profiles=combo(list(owner.naming.profiles));self.profiles.setEditable(True);rl.addWidget(self.profiles);rl.addWidget(button('Klasör ayarlarını yükle',self.load_profile));rl.addWidget(button('Klasör profilini kaydet',self.save_profile))
        rl.addWidget(button('Ana / sezon / S00 şablonu',self.templates));rl.addWidget(label('Ortak yayın yılları','section'))
        self.years={};self.year_labels={};yeargrid=W.QGridLayout();yeargrid.setSpacing(8)
        for i,(key,title) in enumerate([('start_year','Dizi başlangıç'),('end_year','Dizi bitiş'),('season_first','Sezon ilk yıl'),('season_last','Sezon son yıl')]):
            line=(i//2)*2;col=i%2;yearlabel=label(title,'muted');self.year_labels[key]=yearlabel;yeargrid.addWidget(yearlabel,line,col);control=W.QLineEdit();control.setPlaceholderText('YYYY');control.setMaxLength(4);control.setToolTip('Bitiş yılı boşsa sürüyor olarak gösterilir.');yeargrid.addWidget(control,line+1,col);self.years[key]=control
        rl.addLayout(yeargrid)
        rl.addWidget(button('Yılları seçili dosyalara uygula',self.apply_years))
        self.auto_years_button=button('Yılları otomatik bul',lambda:find_archive_years(self),'primary');rl.addWidget(self.auto_years_button)
        rl.addWidget(label('TVmaze’den başlangıç / bitiş ve sezon yılları alınır. Yalnız boş alanlar doldurulur; dosyalar taşınmaz.','muted',True))
        self.subtitles=W.QCheckBox('Eş altyazıları da taşı');rl.addWidget(self.subtitles);rl.addStretch()
        rl.addWidget(label('Dosya adları değişmez.\nHedefi klasör ağacından kontrol edin.','muted',True));rl.addWidget(button('Taşıma önizlemesi / onay',self.apply,'primary'))
        self.notice=label('Yayın yılları tahmin edilmez. Dosyaya çift tıklayarak dizi/sezon bilgilerini doğrulayın.','muted',True);layout.addWidget(self.notice);self.refresh()

    def current(self):
        return dict(self.extras,fields=['title'],separator=' ',folder=self.folder.currentText())
    def choose_destination(self):
        initial=str(self.destination_root or (self.rows[0]['base'] if self.rows else Path.home()))
        folder=W.QFileDialog.getExistingDirectory(self,'Yeni klasörlerin oluşturulacağı arşiv konumu',initial)
        if folder:
            self.destination_root=Path(folder).resolve();self.destination_text.setText(str(self.destination_root));self.destination_text.setToolTip(str(self.destination_root));self.refresh()
    def clear_destination(self):
        self.destination_root=None;self.destination_text.clear();self.refresh()
    def add(self):
        from MedyaSecimi import choose_media
        choose_media(self.owner,'Arşiv Düzenleyici')
    def add_folder(self):
        folder=W.QFileDialog.getExistingDirectory(self,'Video klasörü')
        if not folder:return
        self.owner.add_media_inputs([folder],'Arşiv Düzenleyici',getattr(self.owner,'media_recursive',True))
    def add_paths(self,paths,input_folders=None):
        from Profiller import metadata
        roots=[Path(folder).resolve() for folder in (input_folders or [])]
        known={str(r['path']).casefold() for r in self.rows};errors=[]
        for value in paths:
            path=Path(value).resolve()
            if not path.is_file() or str(path).casefold() in known:continue
            try:
                containing=[root for root in roots if path.is_relative_to(root)]
                base=min(containing,key=lambda root:len(root.parts)).parent if containing else path.parent
                self.rows.append(dict(path=path,base=base,data=metadata(path,'Dizi'),checked=True));known.add(str(path).casefold())
            except Exception as exc:errors.append(path.name+': '+str(exc))
        self.refresh()
        if errors:W.QMessageBox.warning(self,'Eklenemeyen dosyalar','\n'.join(errors))
    def checked(self,item):
        if not self.updating and item.column()==0:self.rows[item.row()]['checked']=item.checkState()==C.Qt.CheckState.Checked;self.refresh()
    def toggle_all(self):
        value=not all(r['checked'] for r in self.rows)
        for row in self.rows:row['checked']=value
        self.refresh()
    def refresh(self,*args):
        if not hasattr(self,'grid') or not hasattr(self,'folder') or self.updating:return
        from Profiller import target_for,validate
        self.updating=True
        try:
            from Profiller import SINGLE_FOLDER
            single=self.folder.currentText()==SINGLE_FOLDER
            if hasattr(self,'folder_help'):self.folder_help.setText('Dizi Adı (Yıl) · sezon alt klasörü oluşturulmaz.' if single else 'Seçtiğiniz düzen canlı klasör ağacında gösterilir.')
            if hasattr(self,'year_labels'):
                for key,control in self.years.items():
                    control.setVisible(not single or key=='start_year');self.year_labels[key].setVisible(not single or key=='start_year')
                self.year_labels['start_year'].setText('Dizi yılı' if single else 'Dizi başlangıç')
            selected=self.grid.currentRow();self.grid.setRowCount(len(self.rows));self.tree.clear();nodes={};jobs=[]
            for i,row in enumerate(self.rows):
                row['target']=None;row['error']=''
                try:
                    data=dict(row['data']);data['number']=data.get('number') or '0'
                    if single:data['season']=data.get('season') or '1'
                    root=self.destination_root or row['base']
                    row['target']=target_for(root/row['path'].name,data,self.current(),'Dizi').with_name(row['path'].name)
                    if row['checked']:jobs.append((row['path'],row['target']))
                except Exception as exc:row['error']=str(exc)
                check=W.QTableWidgetItem();check.setFlags(C.Qt.ItemFlag.ItemIsEnabled|C.Qt.ItemFlag.ItemIsSelectable|C.Qt.ItemFlag.ItemIsUserCheckable);check.setCheckState(C.Qt.CheckState.Checked if row['checked'] else C.Qt.CheckState.Unchecked);self.grid.setItem(i,0,check)
                for col,value in [(1,row['path'].name),(2,str(row['target'].parent) if row['target'] else 'Bilgileri tamamlayın'),(3,row['error'] or ('Zaten aynı' if row['path']==row['target'] else 'Hazır'))]:
                    item=W.QTableWidgetItem(value);item.setToolTip(value+('\nYıl kaynağı: '+row['year_source'] if col==2 and row.get('year_source') else ''));self.grid.setItem(i,col,item)
                if row['target'] and row['checked']:
                    root=self.destination_root or row['base']
                    key=str(root);parent=nodes.get(key)
                    if parent is None:parent=W.QTreeWidgetItem(self.tree,[key]);nodes[key]=parent
                    relative=row['target'].relative_to(root)
                    for part in relative.parts:
                        key+='|'+part
                        if key not in nodes:nodes[key]=W.QTreeWidgetItem(parent,[part])
                        parent=nodes[key]
            self.tree.expandAll();errors=validate(jobs)
            if not self.rows:W.QTreeWidgetItem(self.tree,['Dosya eklediğinizde klasör ağacı burada görünür.'])
            if hasattr(self,'notice'):self.notice.setText(errors[0] if errors else 'Dosya adları korunur. Klasör ağacı yalnız önizlemedir; taşıma son onaydan sonra yapılır.')
            if selected>=0 and selected<len(self.rows):self.grid.selectRow(selected)
        finally:self.updating=False
    def edit_selected(self):
        checked=[i for i,r in enumerate(self.rows) if r['checked']]
        if checked:
            index=self.grid.currentRow() if self.grid.currentRow() in checked else checked[0];self.grid.setCurrentCell(index,1);self.edit_row(index,bulk=True)
        else:self.owner.statusBar().showMessage('Bilgisini düzenlemek için bir dosyayı işaretleyin.',6000)
    def edit_row(self,index,bulk=False):
        row=self.rows[index];targets=[r for r in self.rows if r['checked']] if bulk else [row];original=dict(row['data']);dialog=W.QDialog(self);dialog.setWindowTitle('Dizi ve sezon bilgileri');layout=W.QFormLayout(dialog);layout.setContentsMargins(24,24,24,24);layout.setSpacing(16);controls={}
        layout.addRow(label(f'{len(targets)} işaretli dosya · yalnız değiştirilen alanlar uygulanır' if bulk else row['path'].name,'section',True))
        from Profiller import LABELS,FOLDERS,SINGLE_FOLDER
        mode=combo(FOLDERS);mode.setCurrentText(self.folder.currentText());layout.addRow('Klasör düzeni',mode)
        fieldlabels={}
        for key in ['title','season','start_year','end_year','season_first','season_last']:
            control=W.QLineEdit(row['data'].get(key,'') or (row['data'].get('year','') if key=='start_year' else ''));controls[key]=control;fieldlabels[key]=label(LABELS[key],'muted');layout.addRow(fieldlabels[key],control)
        def mode_changed():
            single=mode.currentText()==SINGLE_FOLDER
            for key in controls:
                shown=not single or key in ['title','start_year']
                controls[key].setVisible(shown);fieldlabels[key].setVisible(shown)
            fieldlabels['start_year'].setText('Dizi yılı' if single else LABELS['start_year'])
        mode.currentTextChanged.connect(mode_changed);mode_changed()
        layout.addRow(button('Bilgileri uygula',dialog.accept,'primary'))
        if dialog.exec()==W.QDialog.DialogCode.Accepted:
            single=mode.currentText()==SINGLE_FOLDER
            changes={k:v.text().strip() for k,v in controls.items() if (not single or k in ['title','start_year']) and v.text().strip()!=str(original.get(k,''))}
            if single and 'start_year' in changes:changes['year']=changes['start_year']
            for target in targets:target['data'].update(changes)
            self.folder.setCurrentText(mode.currentText())
            self.refresh()
    def apply_years(self):
        from Profiller import SINGLE_FOLDER
        single=self.folder.currentText()==SINGLE_FOLDER
        values={'start_year':self.years['start_year'].text().strip(),'year':self.years['start_year'].text().strip()} if single else {k:v.text().strip() for k,v in self.years.items()}
        for row in self.rows:
            if row['checked']:row['data'].update(values)
        self.refresh()
    def load_profile(self):
        p=self.owner.naming.profiles.get(self.profiles.currentText())
        if not p:return
        self.extras={k:v for k,v in p.items() if k in ['root_template','season_template','special_template','series_matches']};self.folder.setCurrentText(p['folder']);self.subtitles.setChecked(p.get('include_subtitles',False));self.refresh()
    def templates(self):
        dialog=W.QDialog(self);dialog.setWindowTitle('Klasör şablonları');layout=W.QFormLayout(dialog);layout.setContentsMargins(24,24,24,24);layout.setSpacing(16);controls={}
        for key,title,default in [('root_template','Ana klasör','{title} ({series_years})'),('season_template','Sezon klasörü','{title} {season} ({season_years})'),('special_template','S00 (isteğe bağlı)','')]:
            control=W.QLineEdit(self.extras.get(key,default));control.setMinimumWidth(400);controls[key]=control;layout.addRow(title,control)
        layout.addRow(label('Özel ana/sezon şablonları için “Özel şablon” düzenini seçin.','muted',True));layout.addRow(button('Önizlemeye uygula',dialog.accept,'primary'))
        if dialog.exec()==W.QDialog.DialogCode.Accepted:self.extras.update({k:v.text().strip() for k,v in controls.items()});self.refresh()
    def save_profile(self):
        from Profiller import save_profiles,DEFAULTS
        from ModernArayuz import PROFILE_FILE
        name=self.profiles.currentText().strip()
        if not name:return
        if name in self.owner.naming.profiles and not self.owner.confirm('Ortak profil güncellensin mi?',name+' profilinin klasör ayarları değişecek; isimlendirme alanları korunacak.'):return
        try:
            profiles=dict(self.owner.naming.profiles);p=dict(profiles.get(name,DEFAULTS['Dizi']));p.update(self.extras,folder=self.folder.currentText(),include_subtitles=self.subtitles.isChecked());profiles[name]=p;save_profiles(PROFILE_FILE,profiles);self.owner.naming.profiles=profiles
            for control in [self.profiles,self.owner.naming.profile]:
                if control.findText(name)<0:control.addItem(name)
            self.owner.statusBar().showMessage('Klasör profili kaydedildi: '+name,6000)
        except Exception as exc:W.QMessageBox.warning(self,'Profil kaydedilemedi',str(exc))
    def remove(self):
        self.rows=[r for r in self.rows if not r['checked']];self.refresh()
    def jobs(self):
        self.refresh();selected=[r for r in self.rows if r['checked']]
        if any(r['error'] for r in selected):raise ValueError('Seçili dosyaların dizi/sezon bilgilerini tamamlayın.')
        jobs=[(r['path'],r['target']) for r in selected]
        if self.subtitles.isChecked():
            from EsAltyazi import companion_jobs
            jobs+=companion_jobs(jobs)
        return selected,jobs
    def apply(self):
        from Profiller import validate,execute
        try:
            selected,jobs=self.jobs();errors=validate(jobs)
            if errors:raise ValueError('\n'.join(errors))
            if not any(s!=t for s,t in jobs):return
            if not self.owner.show_plan('Klasör taşıma son kontrolü · dosya adları korunur',jobs,True):return
            completed_ids={id(row) for row in selected if row['path']!=row['target']}
            journal=execute(jobs,BASE/'Raporlar')
            self.owner.files_moved(jobs)
            self.rows=[row for row in self.rows if id(row) not in completed_ids]
            self.refresh();self.owner.statusBar().showMessage(f'{len(completed_ids)} dosya taşındı ve listeden kaldırıldı. İşlem günlüğü: '+str(journal),12000)
        except Exception as exc:W.QMessageBox.warning(self,'Taşıma durduruldu',str(exc))

class ReviewPage(W.QWidget):
    def __init__(self,owner):
        super().__init__(); self.owner=owner; self.reviews=[]; self.entries=[]; self.session=None; self.visited=[]; self.finished=False; self.displayed=-1; self.baseline=''; self.loading=False; self.session_dirty=False
        install_manual_rules()
        layout=W.QVBoxLayout(self); layout.setContentsMargins(0,12,0,0); layout.setSpacing(14)
        top=W.QHBoxLayout(); top.addWidget(label('Türkçe yazım ve onarım','section')); top.addStretch(); top.addWidget(button('Word bağlantısını kontrol et',self.diagnose)); top.addWidget(button('SRT seç ve Word ile denetle',self.word,'primary')); layout.addLayout(top)
        bar=W.QHBoxLayout()
        for text,fn in [('Word CSV aç',self.csv),('Yerel SRT incele',self.local),('İncelemeye devam et',self.resume),('İlerlemeyi kaydet',lambda:self.persist(False))]: bar.addWidget(button(text,fn))
        bar.addStretch(); layout.addLayout(bar)
        self.detailed=W.QCheckBox('Ayrıntılı Word dilbilgisi taraması (daha yavaş)'); layout.addWidget(self.detailed)
        self.grid=table(['DOSYA / BLOK','İFADE','KATEGORİ','KARAR']); self.grid.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch); self.grid.setColumnWidth(0,230); self.grid.setColumnWidth(2,260); self.grid.setMinimumHeight(150); self.grid.currentCellChanged.connect(self.select); layout.addWidget(self.grid,1)
        self.counter=label('Henüz inceleme yok.','muted'); layout.addWidget(self.counter)
        split=W.QHBoxLayout(); original,ol=card(); edited,el=card(); ol.addWidget(label('KAYNAK CÜMLE','eyebrow')); el.addWidget(label('SONUÇ / ELLE DÜZENLEME','eyebrow'))
        self.original=W.QTextEdit(); self.original.setReadOnly(True); self.edited=W.QTextEdit(); self.original.setMaximumHeight(130); self.edited.setMaximumHeight(130); ol.addWidget(self.original); el.addWidget(self.edited); split.addWidget(original); split.addWidget(edited); layout.addLayout(split)
        self.choices=combo([]); self.choices.setEditable(True); self.choices.currentTextChanged.connect(self.preview); layout.addWidget(self.choices)
        self.note=label('Kaynak metin korunur. Kararlar yeni SRT kaydında uygulanır.','muted',True); layout.addWidget(self.note)
        actions=W.QHBoxLayout()
        for text,fn in [('← Önceki',lambda:self.move(-1)),('Kabul',lambda:self.decide('Kabul')),('Reddet',lambda:self.decide('Reddet')),('Beklet',lambda:self.decide('Beklet')),('Cümleyi elle onayla',self.manual),('Sonraki →',lambda:self.move(1))]: actions.addWidget(button(text,fn))
        actions.addStretch(); actions.addWidget(button('Onaylı SRT kaydet',self.export,'primary')); layout.addLayout(actions)
        self.autosave=C.QTimer(self); self.autosave.setSingleShot(True); self.autosave.setInterval(500); self.autosave.timeout.connect(self.persist)
        self.edited.textChanged.connect(self.draft_changed)

    def current(self):
        return self.entries[self.displayed] if 0<=self.displayed<len(self.entries) else None

    def draft_changed(self):
        if not self.loading and self.reviews: self.session_dirty=True; self.autosave.start()

    def guard(self):
        if self.current() and self.edited.toPlainText()!=self.baseline:
            reply=W.QMessageBox.question(self,'Onaylanmamış düzenleme','Cümlede değişiklik var. Evet: elle onayla. Hayır: vazgeç. İptal: düzenlemeye dön.',W.QMessageBox.StandardButton.Yes|W.QMessageBox.StandardButton.No|W.QMessageBox.StandardButton.Cancel,W.QMessageBox.StandardButton.Cancel)
            if reply==W.QMessageBox.StandardButton.Cancel: return False
            if reply==W.QMessageBox.StandardButton.Yes: return self.manual(advance=False)
            self.loading=True; self.edited.setPlainText(self.baseline); self.loading=False
        return True

    def replace(self,reviews,loaded=False):
        if not self.guard(): return False
        if self.reviews and not self.persist(): return False
        self.reviews=reviews; self.session=None; self.visited=[]; self.finished=False; self.displayed=-1; self.entries=[]
        for ri,review in enumerate(reviews):
            for pi,p in sorted(enumerate(review.proposals),key=lambda pair:(pair[1].cue,pair[1].start)):
                if review.requires_review(p): self.entries.append((ri,pi))
        self.grid.blockSignals(True); self.grid.setRowCount(len(self.entries))
        for i,(ri,pi) in enumerate(self.entries):
            review=reviews[ri]; p=review.proposals[pi]
            for j,text in enumerate([review.path.name+' · '+str(review.cues[p.cue].number),p.phrase,p.category,p.decision]):
                item=W.QTableWidgetItem(text); item.setToolTip(text); self.grid.setItem(i,j,item)
        self.grid.blockSignals(False)
        self.loading=True; self.original.clear(); self.edited.clear(); self.choices.clear(); self.loading=False
        auto=sum(p.decision=='Otomatik' for r in reviews for p in r.proposals)
        self.counter.setText(f'{len(self.entries)} incelenecek öneri · {auto} otomatik düzeltme')
        if self.entries: self.grid.setCurrentCell(0,1); self.select(0)
        self.session_dirty=True
        if not loaded: self.persist()
        return True

    def select(self,row,*args):
        if row==self.displayed or not 0<=row<len(self.entries): return
        old=self.displayed
        if not self.guard():
            self.grid.blockSignals(True)
            if old>=0:self.grid.setCurrentCell(old,1)
            self.grid.blockSignals(False); return
        self.displayed=row; self.finished=False; ri,pi=self.entries[row]; review=self.reviews[ri]; p=review.proposals[pi]
        self.loading=True; self.original.setPlainText(review.cues[p.cue].text); self.choices.clear()
        choices=[c for c in p.choices if not review.acceptance_problem(p,c)]
        for choice in choices: self.choices.addItem(' '.join(choice.splitlines()),choice)
        chosen=p.replacement or (choices[0] if choices else '')
        self.choices.setCurrentText(' '.join(chosen.splitlines())); self.loading=False; self.preview()
        self.counter.setText(f'Öneri {row+1}/{len(self.entries)} · Blok {review.cues[p.cue].number} · {p.decision}')

    def candidate(self):
        index=self.choices.currentIndex()
        if index>=0 and self.choices.currentText()==self.choices.itemText(index): return self.choices.itemData(index) or self.choices.currentText()
        return self.choices.currentText()

    def preview(self,*args):
        if self.loading or not self.current(): return
        if self.edited.toPlainText()!=self.baseline and not self.guard():
            self.choices.blockSignals(True);self.choices.setCurrentText(getattr(self,'last_candidate',''));self.choices.blockSignals(False);return
        ri,pi=self.current(); review=self.reviews[ri]; p=review.proposals[pi]; text=self.candidate(); issue=review.acceptance_problem(p,text)
        result=review.cue_text(p.cue)
        if not issue:
            edits=[(o.start,o.end,o.replacement) for o in review.proposals if o is not p and o.cue==p.cue and o.decision in ('Kabul','Otomatik')]
            edits.append((p.start,p.end,text)); result=review.cues[p.cue].text
            for start,end,replacement in sorted(edits,reverse=True): result=result[:start]+replacement+result[end:]
        self.loading=True; self.edited.setPlainText(result); self.loading=False; self.baseline=result; self.note.setText(issue or p.note or 'Öneriyi kontrol edip karar verin.')
        self.last_candidate=self.choices.currentText()
        self.session_dirty=True; self.autosave.start()

    def move(self,delta):
        row=self.displayed+delta
        if 0<=row<len(self.entries): self.grid.setCurrentCell(row,1)

    def decide(self,decision):
        if not self.current() or not self.guard(): return
        ri,pi=self.current(); review=self.reviews[ri]; p=review.proposals[pi]
        try:
            review.decide(p,decision,self.candidate()); self.grid.item(self.displayed,3).setText(p.decision); self.record_visit(); self.baseline=self.edited.toPlainText(); self.persist(); self.advance()
        except Exception as exc: W.QMessageBox.warning(self,'Karar uygulanmadı',str(exc))

    def record_visit(self):
        point=list(self.current())
        if point not in self.visited:self.visited.append(point)

    def advance(self):
        if self.displayed+1<len(self.entries): self.move(1)
        else: self.finished=True; self.counter.setText('Öneri listesinin sonu. Kararları kaydedebilir veya geri dönebilirsiniz.'); self.persist()

    def manual(self,advance=True):
        if not self.current(): return False
        ri,pi=self.current()
        try:
            accept_sentence(self.reviews[ri],self.reviews[ri].proposals[pi],self.edited.toPlainText())
            self.baseline=self.edited.toPlainText(); self.grid.item(self.displayed,3).setText('Elle onaylandı'); self.record_visit(); self.persist()
            if advance:self.advance()
            return True
        except Exception as exc: W.QMessageBox.warning(self,'Cümle onaylanmadı',str(exc)); return False

    def persist(self,silent=True):
        self.autosave.stop()
        if not self.reviews:return True
        try:
            from IncelemeOturumu import new_session_path,save_session
            if self.session is None:self.session=new_session_path(BASE/'Oturumlar')
            draft='MediAsistQtDraftV1:'+json.dumps(dict(candidate=self.candidate(),sentence=self.edited.toPlainText() if self.edited.toPlainText()!=self.baseline else ''),ensure_ascii=False) if self.current() else ''
            save_session(self.session,self.reviews,cursor=list(self.current()) if self.current() else None,draft=draft,visited=self.visited,finished=self.finished)
            self.session_dirty=False
            self.owner.statusBar().showMessage('İnceleme kaydedildi: '+self.session.name,6000)
            return True
        except Exception as exc:
            self.session_dirty=True; self.note.setText('İlerleme kaydedilemedi: '+str(exc))
            if not silent: W.QMessageBox.warning(self,'İlerleme kaydedilemedi',str(exc))
            return False

    def resume(self):
        paths=list((BASE/'Oturumlar').glob('*.inceleme.json'))
        latest=str(max(paths,key=lambda p:p.stat().st_mtime_ns)) if paths else ''
        filename,_=W.QFileDialog.getOpenFileName(self,'İnceleme oturumunu aç',latest,'İnceleme (*.inceleme.json *.json)')
        if not filename:return
        try:
            from IncelemeOturumu import load_session
            def resolver(path): return W.QFileDialog.getOpenFileName(self,'Kaynak SRT’yi bul: '+path.name,'','SRT (*.srt)')[0]
            loaded=load_session(filename,resolver=resolver)
            if not self.replace(loaded.reviews,loaded=True):return
            self.session=None if loaded.legacy else Path(filename); self.visited=loaded.visited; self.finished=loaded.finished
            if loaded.cursor and tuple(loaded.cursor) in self.entries:
                row=self.entries.index(tuple(loaded.cursor)); self.grid.setCurrentCell(row,1)
                if loaded.draft:
                    if loaded.draft.startswith('MediAsistQtDraftV1:'):
                        draft=json.loads(loaded.draft.split(':',1)[1]);self.choices.setCurrentText(draft.get('candidate',''))
                        if draft.get('sentence'):self.edited.setPlainText(draft['sentence'])
                    else:self.choices.setCurrentText(loaded.draft)
            if loaded.warnings:W.QMessageBox.warning(self,'İnceleme uyarıları','\n'.join(loaded.warnings))
            self.persist()
        except Exception as exc:W.QMessageBox.warning(self,'İnceleme açılamadı',str(exc))

    def csv(self):
        filename,_=W.QFileDialog.getOpenFileName(self,'Word CSV raporu','','CSV (*.csv)')
        if not filename:return
        try:
            from OnarmaOnizleme import Review,load_csv
            rows=load_csv(filename); reviews=[]
            for source in dict.fromkeys(row['dosya'] for row in rows):
                path=Path(source)
                if not path.is_file():
                    chosen,_=W.QFileDialog.getOpenFileName(self,'Rapor kaynağını bul: '+path.name,'','SRT (*.srt)')
                    if not chosen:raise ValueError('Kaynak seçilmedi; inceleme değiştirilmedi.')
                    path=Path(chosen)
                review=Review.load(path); review.add_rows([dict(r,dosya=str(path)) for r in rows if r['dosya']==source]); reviews.append(review)
            self.replace(reviews)
        except Exception as exc:W.QMessageBox.warning(self,'CSV açılamadı',str(exc))

    def local(self):
        paths,_=W.QFileDialog.getOpenFileNames(self,'SRT yerel inceleme','','SRT (*.srt)')
        if not paths:return
        try:
            from OnarmaOnizleme import Review
            reviews=[Review.load(p) for p in paths]; self.replace(reviews)
        except Exception as exc:W.QMessageBox.warning(self,'İnceleme açılamadı',str(exc))

    def diagnose(self):
        def work(cancel,progress):
            from WordBaglanti import diagnose,save_diagnostic
            progress('Word bağlantısı ve Türkçe sözlük kontrol ediliyor...'); result=diagnose(); result['rapor']=str(save_diagnostic(result)); return result
        def done(result):W.QMessageBox.information(self,'Word bağlantısı',result['aciklama']+'\n\nRapor: '+result['rapor'])
        self.owner.run_task(work,done)

    def word(self):
        paths,_=W.QFileDialog.getOpenFileNames(self,'Word ile denetlenecek SRT dosyaları','','SRT (*.srt)')
        if not paths:return
        self.begin_word(paths)

    def begin_word(self,paths):
        if not self.guard() or not self.persist():return
        detailed=self.detailed.isChecked()
        def done(result):
            if result['reviews']:self.replace(result['reviews'])
            self.note.setText(('Durduruldu; tamamlanan dosyalar alındı. ' if result['cancelled'] else 'Denetim tamamlandı. ')+str(result.get('report') or 'Tamamlanan dosya yok.'))
        self.owner.run_task(lambda cancel,progress:inspect_word_files(paths,cancel,progress,detailed),done)

    def export(self):
        if not self.reviews or not self.guard() or not self.persist():return
        if not self.owner.confirm('Onaylı SRT dosyaları kaydedilsin mi?',f'{len(self.reviews)} kaynak korunarak yeni sürüm kaydedilecek. Bekletilen öneriler uygulanmaz.'):return
        def work(cancel,progress):
            from SrtKayit import kaydet
            results=[]
            for review in self.reviews:
                if cancel.is_set():break
                try:results.append(str(kaydet(review)))
                except Exception as exc:results.append(str(review.path)+': Hata: '+str(exc))
            return results
        self.owner.run_task(work,lambda result:W.QMessageBox.information(self,'SRT kayıt sonucu','\n'.join(result)))

class MKVPage(W.QWidget):
    def __init__(self,owner):
        super().__init__(); self.owner=owner; self.jobs=[]; self.folder=None
        layout=W.QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.setSpacing(20)
        layout.addWidget(label('MKV Merkezi','title')); layout.addWidget(label('Türkçe ve İngilizce altyazıları koruyun, SDH/CC ve diğer dilleri çıkarın.','muted'))
        actions=W.QHBoxLayout(); actions.addWidget(button('Klasör seç ve tara',self.scan,'primary')); actions.addWidget(button('Toplu temizlemeyi başlat',self.clean)); actions.addWidget(button('Durdur',owner.stop_task)); actions.addStretch();layout.addLayout(actions)
        f,fl=card(); self.grid=table(['DOSYA','KORUNACAK','ÇIKARILACAK','VARSAYILAN','DURUM']);self.grid.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch);self.grid.setColumnWidth(4,220);fl.addWidget(self.grid);layout.addWidget(f,1)
        self.path=label('Bir arşiv klasörü seçin.','muted',True);layout.addWidget(self.path)
        layout.addWidget(label('Belirsiz dil içeren dosyalar otomatik işlenmez. Yeni MKV doğrulandıktan sonra yayımlanır; mevcut V24 güvenlik kontrolleri kullanılır.','muted',True))
    def scan(self):
        path=W.QFileDialog.getExistingDirectory(self,'Arşiv klasörü')
        if path:self.scan_path(Path(path))
    def scan_path(self,path):
        self.folder=path;self.path.setText(str(path));self.jobs=[];self.grid.setRowCount(0);self.owner.run_task(lambda cancel,progress:mkv_scan(path,cancel,progress),self.show_jobs)
    def show_jobs(self,jobs):
        self.jobs=jobs;self.grid.setRowCount(len(jobs))
        for i,j in enumerate(jobs):
            for col,value in enumerate([j['path'].name,str(len(j.get('kept',[]))),str(len(j.get('removed',[]))),'Türkçe' if j.get('default_id') is not None else 'Yok',j['state']]):
                item=W.QTableWidgetItem(value);item.setToolTip(str(j['path']) if col==0 else value);self.grid.setItem(i,col,item)
    def clean(self):
        ready=[j for j in self.jobs if j['state']=='Hazır']
        if not ready:self.owner.statusBar().showMessage('İşlenecek hazır dosya yok.',6000);return
        if not self.owner.show_plan('MKV son kontrol · '+str(len(ready))+' dosya',[(j['path'],j['path'].with_suffix('.mkv')) for j in ready],True):return
        if not self.owner.confirm('MKV içeriği değiştirilecek',f'{len(ready)} dosyada listelenen altyazılar çıkarılacak. Türkçe/İngilizce korunur, Türkçe varsayılan olur. Onaylıyor musunuz?'):return
        def done(results):
            states=dict(results)
            for job in self.jobs:
                if str(job['path']) in states:job['state']=states[str(job['path'])]
            self.show_jobs(self.jobs)
        self.owner.run_task(lambda cancel,progress:mkv_clean(ready,cancel,progress),done)

class RecoveryPage(W.QWidget):
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.findings=[];self.folder=None
        layout=W.QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(18);layout.addWidget(label('Kurtarma Merkezi','title'));layout.addWidget(label('Kalıntıları inceleyin, yedeği doğrulayın, mevcut dosyalara dokunmadan geri yükleyin.','muted'))
        bar=W.QHBoxLayout();bar.addWidget(button('Klasör seç ve tara',self.scan,'primary'));bar.addWidget(button('Seçili yedeği önizle / geri yükle',self.restore));bar.addWidget(button('İşlem günlüklerini göster',self.history));bar.addStretch();layout.addLayout(bar)
        f,fl=card();self.grid=table(['DOSYA','TÜR','BOYUT','KURTARMA DURUMU','MKV YAPISI','V / S / A','AÇIKLAMA']);self.grid.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch);self.grid.setColumnWidth(3,210);self.grid.setMinimumHeight(200);fl.addWidget(self.grid);layout.addWidget(f,2)
        self.logs=W.QTextEdit();self.logs.setReadOnly(True);self.logs.setPlaceholderText('Eski ve yeni işlem günlükleri burada gösterilir.');layout.addWidget(self.logs,1)
        self.report=label('Kurtarma taraması salt okunurdur.','muted',True);layout.addWidget(self.report)
    def scan(self):
        path=W.QFileDialog.getExistingDirectory(self,'Kurtarma tarama klasörü')
        if path:self.scan_path(Path(path))
    def scan_path(self,path):
        self.folder=path;self.findings=[];self.grid.setRowCount(0)
        def work(cancel,progress):
            from KurtarmaV2 import scan,save_report
            progress('Kurtarma kalıntıları ve MKV yapıları inceleniyor...');findings=scan(path);return findings,save_report(path,findings)
        def done(result):self.show_findings(result[0]);self.report.setText('Tarama raporu: '+str(result[1]))
        self.owner.run_task(work,done)
    def show_findings(self,findings):
        self.findings=findings;self.grid.setRowCount(len(findings))
        for i,row in enumerate(findings):
            values=[row['file'],row['kind'],f"{row['size']/1024/1024:.2f} MB",row['status'],row['mkv_durumu'],f"{row['video_izi']} / {row['ses_izi']} / {row['altyazi_izi']}",row['aciklama']]
            for col,value in enumerate(values):item=W.QTableWidgetItem(str(value));item.setToolTip(str(value));self.grid.setItem(i,col,item)
    def restore(self):
        row=self.grid.currentRow()
        if not 0<=row<len(self.findings) or self.findings[row]['kind']!='backup':W.QMessageBox.information(self,'Yedek seçin','Listeden tek bir .backup satırı seçin.');return
        path=self.findings[row]['file']
        def work(cancel,progress):
            from KurtarmaGuvenli import preview
            progress('Yedek yapısı ve SHA-256 hesaplanıyor...');return preview(path)
        def done(plan):
            text=f"Yedek: {plan['backup']}\nHedef: {plan['destination']}\nBoyut: {plan['size']} bayt\nSHA-256: {plan['sha256']}\n\nYedek korunur; mevcut hedefin üzerine yazılmaz. MKV yapısı okunmuştur, tüm medya oynatılarak doğrulanmamıştır."
            if not self.owner.confirm('Geri yükleme önizlemesi',text):return
            if not self.owner.confirm('Son onay','Yedeğin doğrulanan kopyası hedefe yayımlansın mı?'):return
            def restore_work(cancel,progress):
                from KurtarmaGuvenli import restore
                progress('Yedek kopyalanıyor ve SHA-256 doğrulanıyor...');return restore(plan)
            self.owner.run_task(restore_work,lambda target:W.QMessageBox.information(self,'Kurtarma tamamlandı','Kopya doğrulandı. Yedek korundu.\n'+str(target)))
        self.owner.run_task(work,done)
    def history(self):
        root=self.folder or BASE
        def work(cancel,progress):
            paths=sorted(set(root.rglob('DiziAdlandirici_islem.log'))|set(root.rglob('MediAsist_*.jsonl'))|set((BASE/'Raporlar').glob('MediAsist_*.jsonl')))
            chunks=[]
            for path in paths:
                if cancel.is_set():break
                try:chunks.append('DOSYA: '+str(path)+'\n'+path.read_text(encoding='utf8',errors='replace'))
                except OSError as exc:chunks.append(str(exc))
            return '\n\n'.join(chunks) or 'İşlem günlüğü bulunamadı.'
        self.owner.run_task(work,self.logs.setPlainText)

def wire_naming(page):
    """Add V24 analysis and title controls to the existing Qt profile screen."""
    bar=W.QGridLayout();bar.setHorizontalSpacing(12);bar.setVerticalSpacing(10)
    commands=[('Analiz et',lambda:analyze_names(page),'primary'),('TMDB / IMDb ile bul',lambda:search_name(page),None),('İç başlığı eşitle',lambda:sync_titles(page),None),('Dizi eşleştir',lambda:match_series(page),None),('Analiz ayarları',lambda:analysis_settings(page),None),('Eksik yayıncı / kaynak',lambda:missing_source(page),None),('Profil biçimine dön',lambda:profile_format(page),None)]
    page.command_buttons={}
    for i,(text,fn,role) in enumerate(commands):
        control=button(text,fn,role);bar.addWidget(control,i//4,i%4);page.command_buttons[text]=control
    toggle=button('Tümünü seç / kaldır',lambda:toggle_all(page))
    page.file_actions.insertWidget(page.file_actions.count()-1,toggle)
    page.command_buttons['Tümünü seç / kaldır']=toggle
    page.layout().insertLayout(1,bar)

def profile_format(page):
    for row in page.rows:
        if row['checked']:row.pop('override_filename',None)
    page.refresh()

def checked_index(page):
    checked=[i for i,r in enumerate(page.rows) if r['checked']]
    if not checked:
        page.owner.statusBar().showMessage('İşlem için dosyanın yanındaki kutuyu işaretleyin.',6000);return None
    index=page.files.currentRow() if page.files.currentRow() in checked else checked[0]
    page.files.setCurrentCell(index,1);return index

def toggle_all(page):
    checked=not all(r['checked'] for r in page.rows)
    for row in page.rows:row['checked']=checked
    page.refresh()

def analysis_settings(page):
    dialog=W.QDialog(page);dialog.setWindowTitle('Analiz ayarları');layout=W.QVBoxLayout(dialog);layout.setContentsMargins(26,26,26,26);layout.setSpacing(16)
    layout.addWidget(label('Ad ve medya analizi','section'));layout.addWidget(label('Analiz et doğrudan başlar. Bu isteğe bağlı tercihler, profili kaydettiğinizde profilinizle birlikte saklanır.','muted',True))
    exact=W.QCheckBox('Profil yerine klasik noktalı ad biçimini kullan');exact.setChecked(page.extras.get('analysis_exact',False));layout.addWidget(exact)
    from VideoBilgisi import SOURCES
    layout.addWidget(label('Dosyada kaynak türü yoksa kullanılacak değer','muted'));rip=combo(['Bilinmiyor / Ekleme',*SOURCES]);rip.setCurrentText(page.extras.get('analysis_source','Bilinmiyor / Ekleme'));layout.addWidget(rip);layout.addWidget(button('Ayarları uygula',dialog.accept,'primary'))
    if dialog.exec()!=W.QDialog.DialogCode.Accepted:return
    page.extras.update(analysis_exact=exact.isChecked(),analysis_source=rip.currentText())
    page.owner.statusBar().showMessage('Analiz ayarları güncellendi. Analiz et ile başlayabilirsiniz.',7000)

def find_archive_years(page):
    selected=[(row,copy.deepcopy(row['data'])) for row in page.rows if row['checked']]
    if not selected:
        page.owner.statusBar().showMessage('Yıl bilgisi için dosyaları işaretleyin.',6000);return
    known=copy.deepcopy(page.owner.naming.extras.get('series_matches',{}));known.update(copy.deepcopy(page.extras.get('series_matches',{})))
    def work(cancel,progress):
        from KolayAdlandirici import search_series,series_years
        results=[];pending={};errors={};resolved={};dates={}
        for row,data in selected:
            if cancel.is_set():break
            key=series_key(data);title=data.get('title','')
            progress('Yayın yılları alınıyor: '+title)
            try:
                if key in pending or key in errors:continue
                chosen=known.get(key) or resolved.get(key)
                if not chosen:
                    candidates=search_series(title)
                    expected=str(data.get('start_year') or data.get('year') or '').strip()
                    dated=[item for item in candidates if str(item.get('premiered') or '')[:4]==expected] if expected else candidates
                    if len(dated)==1:chosen=dated[0]
                    elif candidates:pending[key]=dated or candidates;continue
                    else:raise ValueError('Dizi bulunamadı; adını kontrol edin.')
                    resolved[key]=chosen
                identity=chosen['id']
                if identity not in dates:dates[identity]=series_years(identity)
                details=dates[identity];updates=dict(details['series'])
                season=int(data.get('season') or 1)
                updates.update(details['seasons'].get(season,{}))
                results.append((row,key,updates,details['show']))
            except Exception as exc:errors[key]=title+': '+str(exc)
        return results,pending,errors
    def done(value):
        results,pending,errors=value;count=0;missing=set()
        from Profiller import SINGLE_FOLDER
        for row,key,updates,show in results:
            changes={field:text for field,text in updates.items() if text and not row['data'].get(field)}
            if changes:row['data'].update(changes);count+=1
            page.extras.setdefault('series_matches',{})[key]=show
            page.extras['series_matches'][series_key(row['data'])]=show
            row['year_source']=show.get('url','https://www.tvmaze.com')
            needed=['start_year'] if page.folder.currentText()==SINGLE_FOLDER else ['start_year','season_first']
            if any(not row['data'].get(field) for field in needed):missing.add(row['data'].get('title',''))
        for field,control in page.years.items():
            values={row['data'].get(field,'') for row,_ in selected}
            control.setText(next(iter(values)) if len(values)==1 else '')
        page.refresh()
        matched=False
        for key,candidates in pending.items():
            chosen=choose_series_match(page,candidates)
            if chosen:page.extras.setdefault('series_matches',{})[key]=chosen;matched=True
        if matched:find_archive_years(page);return
        page.owner.statusBar().showMessage(f'{count} dosyada boş yıl alanları TVmaze bilgileriyle dolduruldu. Klasör ağacını kontrol edin.',12000)
        notes=list(errors.values())
        if missing:notes.append('Bazı tarihler kaynakta yok; bu alanlar boş bırakıldı: '+', '.join(sorted(missing)))
        if notes:W.QMessageBox.information(page,'Yıl bilgileri','\n\n'.join(notes))
    page.owner.run_task(work,done)

def series_key(data):
    from KolayAdlandirici import normalize
    return normalize(str(data.get('title') or ''))+'|'+str(data.get('start_year') or data.get('year') or '').strip()

def choose_series_match(page,candidates):
    dialog=W.QDialog(page);dialog.setWindowTitle('Doğru diziyi seçin');dialog.resize(800,480)
    layout=W.QVBoxLayout(dialog);layout.setContentsMargins(24,24,24,24);layout.setSpacing(16)
    layout.addWidget(label('Aynı ad ve yılda birden fazla dizi olabilir. Kanal ve başlangıç tarihini kontrol edin.','muted',True))
    view=table(['Dizi','İlk yayın','Kanal / platform','Ülke','Durum']);view.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
    view.setRowCount(len(candidates))
    for i,item in enumerate(candidates):
        channel=item.get('webChannel') or item.get('network') or {}
        country=(channel.get('country') or {}).get('name','')
        for j,text in enumerate([item.get('name',''),item.get('premiered') or 'Bilinmiyor',channel.get('name',''),country,item.get('status','')]):view.setItem(i,j,W.QTableWidgetItem(str(text)))
    view.resizeColumnsToContents();view.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch);layout.addWidget(view,1)
    layout.addWidget(label('Seçiminiz bu dizinin işaretli dosyalarında kullanılacak. Kalıcı saklamak için profili kaydedin.','muted',True))
    bar=W.QHBoxLayout();bar.addStretch();bar.addWidget(button('Vazgeç',dialog.reject));apply=button('Bu diziyle eşleştir',dialog.accept,'primary');apply.setEnabled(False);bar.addWidget(apply);layout.addLayout(bar)
    view.itemSelectionChanged.connect(lambda:apply.setEnabled(view.currentRow()>=0));view.clearSelection();view.setCurrentItem(None)
    if dialog.exec()!=W.QDialog.DialogCode.Accepted or view.currentRow()<0:return None
    return candidates[view.currentRow()]

def match_series(page):
    index=checked_index(page)
    if index is None:return
    row=page.rows[index]
    if row['kind']!='Dizi':page.owner.statusBar().showMessage('Dizi eşleştirme yalnız diziler içindir.',5000);return
    title=row['data'].get('title','');key=series_key(row['data'])
    def work(cancel,progress):
        from KolayAdlandirici import search_series
        progress('Dizi kayıtları aranıyor: '+title);return search_series(title)
    def done(candidates):
        if not candidates:W.QMessageBox.information(page,'Dizi eşleştirme','Dizi bulunamadı. Bilgileri düzenle bölümünden dizi adını kontrol edin.');return
        chosen=choose_series_match(page,candidates)
        if chosen:
            page.extras.setdefault('series_matches',{})[key]=chosen
            analyze_names(page)
    page.owner.run_task(work,done)

def analyze_names(page):
    selected=[(i,copy.deepcopy(r)) for i,r in enumerate(page.rows) if r['checked']]
    if not selected:
        page.owner.statusBar().showMessage('Analiz için dosya ekleyin ve yanındaki kutuyu işaretleyin.',7000);return
    use_exact=page.extras.get('analysis_exact',False)
    from VideoBilgisi import SOURCES
    source=page.extras.get('analysis_source');rip_value=source if source in SOURCES else None
    pending_matches={}
    remembered=copy.deepcopy(page.extras.get('series_matches',{}))
    def work(cancel,progress):
        from KolayAdlandirici import analyze,EpisodeLookupError
        from Profiller import metadata
        from VideoBilgisi import technical_fields
        results=[]
        for index,row in selected:
            if cancel.is_set():break
            path=row['path'];progress('Ad / medya analizi: '+path.name)
            try:
                if row['kind']=='Dizi':
                    if row['data'].get('number_last'):raise ValueError('Çok bölümlü dosyada bölüm adını elle doğrulayın; teknik alanlar bu analizde değiştirilmedi.')
                    try:
                        lookup={}
                        year=str(row['data'].get('start_year') or row['data'].get('year') or '').strip()
                        if year:lookup.update(show_year=year,show_name=row['data'].get('title') or metadata(path,'Dizi')['title'])
                        chosen=remembered.get(series_key(row['data']))
                        if chosen:lookup.update(show_id=chosen['id'])
                        publisher,filename=analyze(path,read_media=True,rip_source=rip_value,**lookup)
                    except EpisodeLookupError as exc:
                        if exc.candidates:pending_matches.setdefault(series_key(row['data']),exc.candidates)
                        from VideoBilgisi import source_type
                        technical=technical_fields(path,source_type(path) or rip_value)
                        parsed=metadata(Path('Film.2024.'+'.'.join(technical)+path.suffix),'Film')
                        data={k:v for k,v in parsed.items() if k in ['resolution','bit','codec','channels','source'] and v}
                        results.append((index,data,None,'Teknik bilgiler okundu; bölüm adı korunuyor. '+str(exc)))
                        continue
                    data=metadata(Path(filename),'Dizi');data['group']=publisher
                    results.append((index,{k:v for k,v in data.items() if v!=''},filename if use_exact else None,''))
                else:
                    technical=technical_fields(path,rip_value);data=metadata(Path('Film.2024.'+'.'.join(technical)+path.suffix),'Film')
                    results.append((index,{k:v for k,v in data.items() if k in ['resolution','bit','codec','channels','source'] and v},None,''))
            except Exception as exc:results.append((index,{},None,str(exc)))
        return results
    def done(results):
        messages=[]
        for index,data,override,error in results:
            row=page.rows[index]
            if error:messages.append((error,row['path'].name))
            if not data:continue
            row['data'].update(data)
            if override:row['override_filename']=override
            else:row.pop('override_filename',None)
        page.refresh()
        matched=False
        for key,candidates in pending_matches.items():
            chosen=choose_series_match(page,candidates)
            if chosen:
                page.extras.setdefault('series_matches',{})[key]=chosen;matched=True
        if matched:
            analyze_names(page);return
        if messages:
            grouped={}
            for reason,name in messages:grouped.setdefault(reason,[]).append(name)
            summary='\n\n'.join(f'{len(names)} dosya: {reason}' for reason,names in grouped.items())
            box=W.QMessageBox(page);box.setWindowTitle('Analiz sonucu');box.setIcon(W.QMessageBox.Icon.Information)
            box.setText(summary);box.setInformativeText('Dosyalar değiştirilmedi. Doğru kaydı seçmek veya seçimi değiştirmek için Dizi eşleştir düğmesini kullanabilirsiniz.')
            box.setDetailedText('\n\n'.join(reason+'\n'+'\n'.join(names) for reason,names in grouped.items()));box.exec()
    page.owner.run_task(work,done)

def missing_source(page):
    if not any(r['checked'] for r in page.rows):page.owner.statusBar().showMessage('Yayıncı / kaynak için dosya işaretleyin.',6000);return
    from VideoBilgisi import SOURCES
    dialog=W.QDialog(page);dialog.setWindowTitle('Eksik yayıncı ve kaynak');layout=W.QVBoxLayout(dialog);layout.setContentsMargins(26,26,26,26);layout.setSpacing(14)
    layout.addWidget(label('Yayıncı kutusunun seçili olması yalnızca bu alanı dosya adına dahil eder. Değer boşsa aşağıya PSA gibi bir yayıncı yazın.','muted',True))
    publisher=W.QLineEdit(page.extras.get('last_publisher',''));publisher.setPlaceholderText('Yayıncıyı buraya yazın: PSA');publisher.setObjectName('publisher_value');rip=combo(['Bilinmiyor / Ekleme',*SOURCES]);layout.addWidget(publisher);layout.addWidget(rip);layout.addWidget(label('Yalnız seçili dosyalardaki boş alanlar doldurulur. Dosya değiştirilmez.','muted',True));layout.addWidget(button('Önizlemeye uygula',dialog.accept,'primary'))
    if dialog.exec()!=W.QDialog.DialogCode.Accepted:return
    from Profiller import component
    try:
        value=publisher.text().strip()
        if value:
            component(value);page.extras['last_publisher']=value
        for row in page.rows:
            if not row['checked']:continue
            missing_group=not row['data'].get('group');missing_rip=not row['data'].get('source')
            if not row['data'].get('group') and value:row['data']['group']=value
            if not row['data'].get('source') and rip.currentIndex()>0:row['data']['source']=rip.currentText()
            if row.get('override_filename'):
                filename=row['override_filename']
                if value and missing_group:filename=Path(filename).stem+'-'+value+Path(filename).suffix
                if rip.currentIndex()>0 and missing_rip:
                    from VideoBilgisi import replace_preview_source
                    filename=replace_preview_source(filename,rip.currentText())
                row['override_filename']=filename
        page.refresh()
    except Exception as exc:W.QMessageBox.warning(page,'Önizleme güncellenmedi',str(exc))

def search_name(page):
    index=checked_index(page)
    if index is None:return
    row=page.rows[index];dialog=W.QDialog(page);dialog.setWindowTitle('TMDB / IMDb ile adı doğrula');dialog.resize(650,350);layout=W.QVBoxLayout(dialog);layout.setContentsMargins(26,26,26,26);layout.setSpacing(16)
    layout.addWidget(label(row['path'].name,'section',True));query=W.QLineEdit(row['data']['title']);layout.addWidget(query)
    bar=W.QHBoxLayout()
    def site(provider):
        from WebArama import search_url
        try:G.QDesktopServices.openUrl(C.QUrl(search_url(provider,query.text())))
        except Exception as exc:W.QMessageBox.warning(dialog,'Arama açılamadı',str(exc))
    for provider in ['TMDB','IMDb']:bar.addWidget(button(provider+'’de ara',lambda checked=False,p=provider:site(p)))
    layout.addLayout(bar);layout.addWidget(label('Bulduğunuz bölüm adı:' if row['kind']=='Dizi' else 'Bulduğunuz film adı:','muted'))
    found=W.QLineEdit();layout.addWidget(found);layout.addWidget(label('Kaynak yıl ve teknik alanlar korunarak yalnız ad bilgisi önizlemeye aktarılır.','muted',True));layout.addWidget(button('Adı önizlemeye aktar',dialog.accept,'primary'))
    if dialog.exec()!=W.QDialog.DialogCode.Accepted or not found.text().strip():return
    row['data']['episode_title' if row['kind']=='Dizi' else 'title']=found.text().strip();row.pop('override_filename',None);page.refresh()

def sync_titles(page):
    selected=[r['path'] for r in page.rows if r['checked'] and r['path'].is_file()]
    if not selected:page.owner.statusBar().showMessage('İç başlık eşitlemek için dosya işaretleyin.',6000);return
    if not page.owner.confirm('MKV iç başlıkları eşitlensin mi?',f'{len(selected)} dosyanın iç başlığı mevcut dosya adıyla eşitlenecek. Dosya adları değişmez.'):return
    def work(cancel,progress):
        from IcBaslik import esitle
        result=[]
        for path in selected:
            if cancel.is_set():break
            progress('İç başlık: '+path.name);result.append(path.name+': '+esitle(path))
        return result
    page.owner.run_task(work,lambda result:W.QMessageBox.information(page,'İç başlık sonucu','\n'.join(result)))
