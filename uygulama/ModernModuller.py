"""Qt controls for V24 tools. No Tk windows or companion applications."""
import copy
import os
import json
import re
import threading
from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PanelWidgets import W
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
    from BilesenYollari import find_tool,origin,lightweight_build
    frozen=bool(getattr(sys,'frozen',False));rows=[]
    rows.append(('Çalışma ortamı','Pakete dahil' if frozen else 'Geliştirme ortamı','Uygulamayı çalıştırma','Python kurulması gerekmez.' if frozen else 'Kaynak koddan çalıştırılıyor.',sys.executable))
    for name,usage in [('ffmpeg','Ses çözümleme ve otomatik senkron'),('ffprobe','Video bilgilerini okuma'),('mkvmerge','MKV ses/altyazı düzenleme ve gömme'),('mkvpropedit','MKV iç başlıklarını eşitleme'),('mkvextract','MKV içindeki parçaları çıkarma'),('7z','ZIP/RAR arşivlerini açma')]:
        path=find_tool(name)
        rows.append((name,origin(name) if path else ('Bileşen eksik' if lightweight_build() else 'Paket eksik'),
                     usage,'Ek kurulum gerekmez.' if path else
                     ('Sistemde uyumlu araç bulunamadı. Doğrulanmış ZIP yükle seçeneğini kullanın.' if lightweight_build()
                      else 'MediAsist paketini eksiksiz yeniden açın.'),path or ''))
    try:
        from OnarmaOnizleme import COMMON_WORDS,ACCENT_POOL
        local_ready=bool(COMMON_WORDS and ACCENT_POOL)
    except Exception:local_ready=False
    rows.append(('Dahili Türkçe denetim','Hazır' if local_ready else 'Paket eksik','Word olmadan yerel yazım ve SRT inceleme','İnternet ve Word gerekmez.' if local_ready else 'Sözlük dosyalarını içeren MediaSist paketini yeniden açın.',''))
    try:bridge=importlib.util.find_spec('win32com.client') is not None
    except (ImportError,ValueError):bridge=False
    rows.append(('Word bağlantı paketi','Pakete dahil' if bridge and frozen else 'Hazır' if bridge else 'İsteğe bağlı','Word ile Türkçe denetim',
                 'Word varsa ek denetim kullanılabilir.' if bridge else 'Dahili Türkçe denetim kullanılabilir.',''))
    registered=False
    if sys.platform=='win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,r'Word.Application\CLSID'):registered=True
        except OSError:pass
    rows.append(('Microsoft Word / Türkçe sözlük','İsteğe bağlı · test edilebilir' if registered else 'İsteğe bağlı · kurulu değil',
                 'Word ile Türkçe denetim','Ek Word denetimi içindir; temel Türkçe denetim Word olmadan çalışır.',''))
    try:video=importlib.util.find_spec('PySide6.QtMultimedia') is not None
    except (ImportError,ValueError):video=False
    rows.append(('Video önizleme','Bileşen bulundu' if video else 'Bileşen eksik','Altyazı videosunu oynatma',
                 'Oynatma, seçtiğiniz videoyla doğrulanır.' if video else 'MediaSist paketini eksiksiz yeniden açın.',''))
    try:
        from OtomatikSenkron import tools as sync_tools
        sync_tools();sync_status='Hazır';sync_help='Yerel ses analizi ve güvenli SRT çıktısı.'
    except Exception as exc:sync_status='Kontrol gerekli';sync_help=str(exc)
    rows.append(('Otomatik senkron',sync_status,'Toplu altyazı ses uyumu kontrolü',sync_help,''))
    from RarArsiv import tools
    rar_tools=tools();full=rar_tools['unrar'] or rar_tools['sevenzip'];fallback=rar_tools['bsdtar']
    rows.append(('RAR açıcı','Hazır' if full else 'Sınırlı destek' if fallback else 'Bulunamadı','RAR içindeki bölüm/altyazıları okuma','Hazır' if full else 'RAR bileşenini içeren MediaSist paketini yeniden açın.',full or fallback or ''))
    return rows

def show_installation_status(owner, *, prompt_missing=False):
    dialog=W.QWidget();dialog.setObjectName('workspace')
    layout=W.QVBoxLayout(dialog);layout.setContentsMargins(24,24,24,24);layout.setSpacing(16)
    layout.addWidget(label('Bileşenler ve sağlık kontrolü','section'))
    from BilesenYollari import lightweight_build
    from MedyaBilesenResmi import OFFICIAL
    online_hint=('Eksik araçlar kullanıcı onayıyla resmî kaynaklarından indirilebilir. '
                 if OFFICIAL else
                 'Çevrimiçi indirme kullanılamıyor; doğrulanmış yerel ZIP seçilebilir. ')
    explanation=('Hafif sürüm, bilgisayardaki uyumlu medya araçlarını kullanır. '
                 + online_hint +
                 'Word isteğe bağlıdır.' if lightweight_build() else
                 'Medya araçları ve temel Türkçe denetim MediAsist ile birlikte gelir. '
                 'Word ek denetim için isteğe bağlıdır.')
    layout.addWidget(label(explanation,'muted',True))
    view=table(['Bileşen','Durum','Kullanıldığı yer','Yapılacak']);view.setWordWrap(True);layout.addWidget(view,1)
    external_rows=[]
    def refresh():
        rows=installation_checks()+external_rows;view.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,text in enumerate(row[:4]):
                item=W.QTableWidgetItem(text);item.setToolTip(row[4] or text);view.setItem(i,j,item)
        view.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch);view.resizeRowsToContents()
    refresh()
    bar=W.QHBoxLayout();bar.addWidget(button('Bileşenleri tara',refresh))
    def external_scan():
        from MedyaBilesenGorunum import scan_external_components,diagnostic_table_rows
        if not scan_button.isEnabled():return
        scan_button.setEnabled(False)
        task=Task(lambda cancel,progress:diagnostic_table_rows(scan_external_components()),owner)
        if not hasattr(owner,'_external_component_tasks'):owner._external_component_tasks=[]
        owner._external_component_tasks.append(task)
        def completed(rows):
            external_rows[:]=rows
            refresh()
        def failed(error):
            owner.show_notice('Sistem bileşeni denetimi tamamlanamadı',error)
        def finished():
            scan_button.setEnabled(True)
            if task in owner._external_component_tasks:owner._external_component_tasks.remove(task)
            task.deleteLater()
        task.result.connect(completed)
        task.error.connect(failed)
        task.finished.connect(finished)
        task.start()
    scan_button=button('Sistem araçlarını denetle',external_scan,
                       tooltip='FFmpeg, MKVToolNix ve 7-Zip kurulumlarını yalnızca denetler; hiçbir program kurmaz.')
    bar.addWidget(scan_button)
    def repair():
        if lightweight_build():
            from BilesenYollari import find_tool,GROUP as TOOL_GROUP
            from MedyaBilesenGorunum import LABELS
            from MedyaBilesenResmi import OFFICIAL,install_official
            from MedyaBilesenleri import GROUPS
            missing=[group for group in GROUPS if not all(
                find_tool(name) for name,belongs in TOOL_GROUP.items() if belongs==group)]
            if not missing:
                owner.show_notice('Bileşenler hazır','Gerekli medya araçları bulundu. İndirme yapılmadı.')
                return
            available=[group for group in missing if group in OFFICIAL]
            if not available:
                owner.show_notice('Resmî indirme kaynağı kullanılamıyor',
                    'Doğrulanmış ZIP yükle seçeneğini kullanabilirsiniz. '
                    'Güvenilir kaynağı olmayan bileşen için indirme başlatılmaz.')
                return
            names=[LABELS[group] for group in available]
            selected,ok=W.QInputDialog.getItem(dialog,'Eksik medya bileşeni',
                'Doğrulanmış bileşen seç:',names,0,False)
            if not ok:return
            group=available[names.index(selected)]
            plan=OFFICIAL[group]
            if not owner.confirm('Bileşen indirilsin mi?',
                    LABELS[group]+' için doğrulanmış paket indirilecek.\\n'
                    'Kaynak: '+str(plan['url'])+'\\n'
                    'SHA-256: '+str(plan['sha256'])+'\\n'
                    'Kurulum yalnız MediAsist kullanıcı bileşen klasörüne yapılır.'):
                return
            repair_button.setEnabled(False)
            task=Task(lambda cancel,progress:install_official(group,approved=True),owner)
            if not hasattr(owner,'_external_component_tasks'):owner._external_component_tasks=[]
            owner._external_component_tasks.append(task)
            def completed(value):
                refresh()
                owner.show_notice('Bileşen kuruldu',LABELS[group]+
                    ' sürümü: '+str(value['version']))
            def failed(message):
                owner.show_notice('Bileşen kurulamadı',message)
            def finished():
                try:repair_button.setEnabled(True)
                except RuntimeError:pass
                if task in owner._external_component_tasks:owner._external_component_tasks.remove(task)
                task.deleteLater()
            task.result.connect(completed)
            task.error.connect(failed)
            task.finished.connect(finished)
            task.start()
            return
        rows=installation_checks()
        missing=[row[0] for row in rows if row[1] in ('Paket eksik','Bileşen eksik','Bulunamadı','Kontrol gerekli','Sınırlı destek')]
        refresh()
        if not missing:owner.show_notice('Bileşenler hazır','Gerekli bileşenler bulundu. Ek indirme veya kurulum yapılmadı.');return
        action=getattr(owner,'repair_components',None)
        if action is None:owner.show_notice('Onarım kullanılamıyor','Onarım kurulu MediAsist uygulamasında kullanılabilir.');return
        if owner.confirm('Eksik bileşenler tamamlansın mı?', 'Eksik veya kontrol gerektirenler: '+', '.join(missing)+'\nİmzalı kurulum paketi indirilerek mevcut kurulum onarılacak. Kişisel veriler korunur; Windows yönetici onayı gerekir.'):
            action()
    repair_button=button('Eksik bileşenleri tamamla',repair)
    bar.addWidget(repair_button)
    def local_install():
        """Install only explicitly selected reviewed component ZIPs."""
        from MedyaBilesenGorunum import LABELS
        from MedyaBilesenKurulumu import install_local_reviewed
        choices=list(LABELS)
        captions=[LABELS[group] for group in choices]
        selected,ok=W.QInputDialog.getItem(dialog,'Bileşen seç','Kurulacak araç grubu:',
                                           captions,0,False)
        if not ok:return
        group=choices[captions.index(selected)]
        path,_=W.QFileDialog.getOpenFileName(dialog,'Doğrulanmış ZIP dosyasını seç',
                                            '','ZIP dosyaları (*.zip)')
        if not path:return
        if not owner.confirm('Seçilen bileşen kurulsun mu?',
                LABELS[group]+' için '+Path(path).name+
                '\\nYalnız uygulamanın doğrulanmış SHA-256 kayıtlarıyla eşleşen '
                'dosyalar kabul edilecektir. Program Files ve kişisel medya dosyaları değişmez.'):
            return
        local_button.setEnabled(False)
        task=Task(lambda cancel,progress:install_local_reviewed(group,path,approved=True),owner)
        if not hasattr(owner,'_external_component_tasks'):owner._external_component_tasks=[]
        owner._external_component_tasks.append(task)
        def installed(result):
            refresh()
            owner.show_notice('Bileşen doğrulandı',LABELS[group]+
                              ' kuruldu: '+str(result['version']))
        def install_failed(message):
            owner.show_notice('Bileşen kurulamadı',message)
        def install_finished():
            try:local_button.setEnabled(True)
            except RuntimeError:pass
            if task in owner._external_component_tasks:owner._external_component_tasks.remove(task)
            task.deleteLater()
        task.result.connect(installed)
        task.error.connect(install_failed)
        task.finished.connect(install_finished)
        task.start()
    local_button=button('Doğrulanmış ZIP yükle',local_install,
                        tooltip='Yerel ZIP seçimi ve açık onay gerekir; her dosya SHA-256 ile karşılaştırılır.')
    bar.addWidget(local_button)
    layout.addWidget(label(('Hafif sürümde sistem araçları denetlenir; onaylı ZIP yüklenebilir. '+online_hint) if lightweight_build() else 'Eksik bileşenler için imzalı tam MediAsist kurulum paketiyle onarım yapılır. Word isteğe bağlıdır.','muted',True))
    def word_test():
        owner.open_review();owner.review.diagnose()
    bar.addWidget(button('İsteğe bağlı Word testi',word_test));bar.addStretch();layout.addLayout(bar)
    owner.show_auxiliary('Bileşenler',dialog)
    if prompt_missing and lightweight_build():
        def begin_optional_install():
            from BilesenYollari import find_tool,GROUP as TOOL_GROUP
            from MedyaBilesenleri import GROUPS
            from MedyaBilesenGorunum import LABELS
            from MedyaBilesenResmi import OFFICIAL,install_official
            missing=[group for group in GROUPS if
                not all(find_tool(name) for name,belongs in TOOL_GROUP.items()
                        if belongs==group)]
            if not missing:
                owner.show_notice('Bileşenler hazır',
                    'Bu bilgisayardaki gerekli medya araçları uyumludur. İndirme yapılmadı.')
                return
            unavailable=[group for group in missing if group not in OFFICIAL]
            names=', '.join(LABELS[group] for group in missing)
            if not owner.confirm('Eksik medya araçları', 'Eksik veya uyumsuz gruplar: '+names+
                '\\nŞimdi uygun olanları resmî kaynaklarından indirip '
                'MediAsist bileşen klasörüne kurmak ister misiniz?\\n'
                'Hayır derseniz MediAsist normal çalışır; bu ekrandan sonra kurabilirsiniz.'):
                return
            available=[group for group in missing if group in OFFICIAL]
            if not available:
                owner.show_notice('İndirme kullanılamıyor',
                    'Doğrulanmış resmî kaynak bulunamadı. Uygulama kullanılabilir.')
                return
            repair_button.setEnabled(False)
            local_button.setEnabled(False)
            def work(cancel,progress):
                outcomes={'installed':[],'failed':[],'unavailable':unavailable}
                for group in available:
                    if cancel.is_set():break
                    progress('Bileşen indiriliyor: '+LABELS[group])
                    try:
                        value=install_official(group,approved=True)
                        outcomes['installed'].append(LABELS[group]+' '+str(value['version']))
                    except Exception as exc:
                        outcomes['failed'].append(LABELS[group]+': '+str(exc))
                return outcomes
            task=Task(work,owner)
            if not hasattr(owner,'_external_component_tasks'):
                owner._external_component_tasks=[]
            owner._external_component_tasks.append(task)
            def completed(value):
                refresh()
                summary='Kurulan: '+(', '.join(value['installed']) or 'yok')
                if value['failed']:
                    summary+='\\nKurulamayan: '+'; '.join(value['failed'])
                if value['unavailable']:
                    summary+='\\nKaynağı bulunamayan: '+', '.join(
                        LABELS[group] for group in value['unavailable'])
                summary+='\\nEksikleri daha sonra Bileşenler ekranından tamamlayabilirsiniz.'
                owner.show_notice('Medya bileşeni denetimi tamamlandı',summary)
            def failed(error):
                owner.show_notice('Bileşen kurulumu tamamlanamadı',
                    error+'\\nMediAsist kurulumunuz etkilenmedi.')
            def finished():
                try:
                    repair_button.setEnabled(True)
                    local_button.setEnabled(True)
                except RuntimeError:pass
                if task in owner._external_component_tasks:
                    owner._external_component_tasks.remove(task)
                task.deleteLater()
            task.progress.connect(lambda message:owner.statusBar().showMessage(message))
            task.result.connect(completed)
            task.error.connect(failed)
            task.finished.connect(finished)
            task.start()
        C.QTimer.singleShot(100,begin_optional_install)

class ArchivePage(W.QWidget):
    """Folder-only workflow. Original media and companion filenames survive."""
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.rows=[];self.updating=False;self.extras={};self.destination_root=None
        self._auto_analysis_root='';self.last_analysis=None
        layout=W.QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(14)
        head=W.QHBoxLayout();titles=W.QVBoxLayout();titles.addWidget(label('Arşiv düzenleyici','title'));titles.addWidget(label('Taşıma planını uygulamadan önce kontrol edin.','muted'));head.addLayout(titles);head.addStretch();self.archive_check_button=button('Arşivi kontrol et',self.check_archive,'primary')
        self.missing_button=button('Eksik bölümlere bağlantı ara',lambda:self.open_missing_links(),tooltip='Önce Arşivi kontrol et ile yayımlanmış eksikleri belirleyin. Ardından bu düğmeyle kaynak aramasını açın.');self.missing_button.setEnabled(False);head.addWidget(self.missing_button)
        self.archive_check_button.setToolTip('Seçtiğiniz klasördeki film ve dizileri listeler; çevrimiçi bölüm bilgileriyle eksik bölümleri kontrol eder. Dosyalar değiştirilmez.')
        head.addWidget(self.archive_check_button)
        self.subtitle_check_button=button('Altyazıları kontrol et',self.audit)
        self.subtitle_check_button.setToolTip('Seçtiğiniz klasörde eksik, eşleşmeyen veya eşleşmesi belirsiz ayrı altyazı dosyalarını bulur. Dosya adlarına göre çalışır; dosyalar değiştirilmez.')
        head.addWidget(self.subtitle_check_button);layout.addLayout(head)
        integrity_bar=W.QHBoxLayout();integrity_bar.setSpacing(8)
        self.add_button=button('Dosya / klasör / ZIP / RAR ekle',self.add,'primary');integrity_bar.addWidget(self.add_button)
        self.archive_select_button=button('Arşiv seç',self.choose_analysis_root);integrity_bar.addWidget(self.archive_select_button)
        self.integrity_button=button('Dosya bütünlüğü / kopyalar',self.open_integrity,tooltip='Dosyaları silmeden aynı içerikli kopyaları bulur; SHA-256 kaydıyla sonraki değişiklikleri karşılaştırır.');integrity_bar.addWidget(self.integrity_button)
        integrity_bar.addStretch();layout.addLayout(integrity_bar)
        body=W.QHBoxLayout();body.setSpacing(14);layout.addLayout(body,1);left=W.QVBoxLayout();left.setSpacing(12);body.addLayout(left,1)
        f,fl=card();left.addWidget(f,3);bar=W.QHBoxLayout();bar.addWidget(label('Taşınacak dosyalar','section'));bar.addStretch();fl.addLayout(bar)
        file_toolbar=W.QHBoxLayout();self.apply_button=button('Onayla ve uygula',self.apply,'primary',tooltip='İşaretli dosyaların taşıma planını gösterir. Klasörleme yalnız son onayınızla başlar.');file_toolbar.addStretch();fl.addLayout(file_toolbar)
        self.grid=table(['','MEVCUT DOSYA','YENİ KONUM / HEDEF','DURUM']);self.grid.setColumnWidth(0,40);self.grid.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch);self.grid.horizontalHeader().setSectionResizeMode(2,W.QHeaderView.ResizeMode.Stretch);self.grid.setMinimumHeight(180);self.grid.itemChanged.connect(self.checked);self.grid.cellDoubleClicked.connect(lambda row,col:self.edit_row(row));fl.addWidget(self.grid)
        from ModernArayuz import ActionGrid
        actions=ActionGrid([button('Dizi / sezon bilgisi',self.edit_selected),button('İşaretlileri listeden çıkar',self.remove),button('Tümünü seç / kaldır',self.toggle_all),self.apply_button]);fl.addLayout(actions)
        f,fl=card('preview');left.addWidget(f,2);fl.addWidget(label('CANLI KLASÖR AĞACI','eyebrow'));self.tree=W.QTreeWidget();self.tree.setHeaderHidden(True);self.tree.setStyleSheet('QTreeWidget {background:transparent;border:none;} QTreeWidget::item {padding:5px;}');fl.addWidget(self.tree,1)
        fl.addWidget(label('Dosyalar yalnızca onaydan sonra taşınır.','muted',True))
        profile_body,rl=card();right=W.QScrollArea();right.setWidgetResizable(True);right.setWidget(profile_body);right.setSizePolicy(W.QSizePolicy.Policy.Preferred,W.QSizePolicy.Policy.Ignored);right.setMinimumHeight(220);right.setFixedWidth(320);self.profile_width=320;self.profile_panel=right;self.content_split=body;body.addWidget(right);rl.setSpacing(10);rl.addWidget(label('Klasörleme profili','section'))
        from Profiller import FOLDERS
        self.in_place=W.QCheckBox('Aynı dizi klasöründe düzenle');self.in_place.setToolTip('Sezonları mevcut klasörün içine yerleştirir; klasör adını düzenler. Mevcut başka klasörle birleştirmez.');self.in_place.toggled.connect(self.refresh);rl.addWidget(self.in_place)
        self.undo_in_place_button=button('Son yerinde düzenlemeyi geri al',self.undo_in_place,tooltip='Yalnızca doğrulanabilir son yerinde düzenlemeyi geri alır; dosya çakışmasında işlemi durdurur.');self.undo_in_place_button.setEnabled(False);rl.addWidget(self.undo_in_place_button);self.last_in_place=None
        rl.addWidget(button('İşlem günlüğünden geri al',self.choose_in_place_journal))
        self.folder=combo(FOLDERS);self.folder.setCurrentText('Özel Arşiv Formatım');self.folder.currentTextChanged.connect(self.folder_changed);rl.addWidget(self.folder)
        rl.addWidget(label('Klasör katmanları','muted'))
        self.series_folder=W.QCheckBox('Dizi klasörü');self.series_folder.toggled.connect(self.refresh);rl.addWidget(self.series_folder)
        self.season_folder=W.QCheckBox('Sezon klasörü');self.season_folder.toggled.connect(self.refresh);rl.addWidget(self.season_folder)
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
        rl.addWidget(label('TVmaze’den başlangıç / bitiş ve sezon yılları alınır. Dizi yıllarında boş alanlar doldurulur; sezon yılları kendi kayıtlarına göre düzeltilir. Dosyalar taşınmaz.','muted',True))
        self.poster_auto=W.QCheckBox('Ekleyince TMDB poster aramasını aç');rl.addWidget(self.poster_auto)
        from PosterEkrani import open_posters
        rl.addWidget(button('Poster / klasör simgesi',lambda:open_posters(self)))
        self.subtitles=W.QCheckBox('Eş altyazıları da taşı');rl.addWidget(self.subtitles);rl.addStretch()
        rl.addWidget(label('ZIP / RAR ve otomatik içe aktarmada bölüm adları eklenir. Hedefi klasör ağacından kontrol edin.','muted',True))
        self.notice=label('Yayın yılları tahmin edilmez. Dosyaya çift tıklayarak dizi/sezon bilgilerini doğrulayın.','muted',True);layout.addWidget(self.notice);self.folder_changed()

    def add_imported(self,paths,details,origins,inputs):
        from IceriAktarma import name_data
        from Profiller import SINGLE_FOLDER
        known={str(r['path']).casefold() for r in self.rows}
        folders=[Path(p).resolve() for p in inputs if Path(p).is_dir()]
        for path in paths:
            path=Path(path).resolve()
            if str(path).casefold() in known:continue
            info=details.get(str(path),{});data=info.get('data') or name_data(path)
            roots=[p for p in folders if path.is_relative_to(p)]
            base=Path(origins[str(path)]['base']) if str(path) in origins else min(roots,key=lambda p:len(p.parts)).parent if roots else path.parent
            folder=SINGLE_FOLDER if info.get('single') else self.folder.currentText()
            row=dict(path=path,base=base,input_root=min(roots,key=lambda p:len(p.parts)) if roots else path.parent,data=data,checked=True,auto_import=True,auto_folder=folder,category=info.get('category','Kimlik doğrulanmalı'),import_error=info.get('error',''),zip_source=origins.get(str(path),{}).get('zip',''))
            self.rows.append(row);known.add(str(path).casefold())
        self.subtitles.setChecked(True);self.refresh()

    def current(self):
        return dict(self.extras,fields=['title'],separator=' ',folder=self.folder.currentText(),include_series_folder=self.series_folder.isChecked(),include_season_folder=self.season_folder.isChecked())
    def folder_layer_defaults(self,folder):
        from Profiller import SINGLE_FOLDER
        if folder=='Klasörleme yok':return False,False
        if folder=='Yalnız dizi':return True,False
        if folder=='Yalnız sezon':return False,True
        if folder=='Dizi ve sezon':return True,True
        if folder==SINGLE_FOLDER:return True,False
        return True,True
    def set_folder_layers(self,series,season):
        from Profiller import SINGLE_FOLDER
        folder=self.folder.currentText()
        if folder=='Klasörleme yok':series=season=False
        if folder==SINGLE_FOLDER:season=False
        for control,value in ((self.series_folder,series),(self.season_folder,season)):
            control.blockSignals(True);control.setChecked(bool(value));control.blockSignals(False)
        self.series_folder.setEnabled(folder!='Klasörleme yok')
        self.season_folder.setEnabled(folder not in ('Klasörleme yok',SINGLE_FOLDER))
    def folder_changed(self,*args):
        self.set_folder_layers(*self.folder_layer_defaults(self.folder.currentText()))
        self.refresh()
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
        from UygulamaAyarlari import SETTINGS_FILE,save
        self.owner.preferences['archive_root']=str(Path(folder).resolve())
        save(self.owner.preferences,SETTINGS_FILE)
        self.owner.add_media_inputs([folder],'Arşiv Düzenleyici',getattr(self.owner,'media_recursive',True))
    def audit(self):
        folder=W.QFileDialog.getExistingDirectory(self,'Denetlenecek arşiv klasörü')
        if not folder:return
        from AltyaziEsleme import audit_archive
        self.owner.run_task(lambda cancel,progress:audit_archive(folder,cancel,progress),lambda result:self.show_audit(folder,result))
    def check_archive(self):
        if getattr(self.owner,'_task',None) is not None:
            self.owner.show_notice('Arşiv kontrolü bekliyor','Önce devam eden işlemi tamamlayın veya Durdur ile durdurun.');return False
        root=self.owner.preferences.get('archive_root','')
        if not root or not Path(root).is_dir():
            try:
                parents=[str(row['path'].parent.resolve()) for row in self.rows]
                root=os.path.commonpath(parents) if parents else ''
            except (ValueError,OSError):root=''
            if root and len(Path(root).parts)<2:root=''
        if root and Path(root).is_dir():return self.start_analysis(root)
        return self.choose_analysis_root()

    def choose_analysis_root(self):
        from UygulamaAyarlari import SETTINGS_FILE,save
        initial=self.owner.preferences.get('archive_root','')
        folder=W.QFileDialog.getExistingDirectory(self,'Arşiv kökü seç',initial if Path(initial).is_dir() else str(Path.home()))
        if not folder:return
        self.owner.preferences['archive_root']=str(Path(folder).resolve())
        save(self.owner.preferences,SETTINGS_FILE)
        if self.start_analysis(folder):self._auto_analysis_root=self.owner.preferences['archive_root']
    def auto_analyze_saved_root(self):
        root=str(self.owner.preferences.get('archive_root') or '')
        if root and Path(root).is_dir() and root.casefold()!=self._auto_analysis_root.casefold():
            if self.start_analysis(root):self._auto_analysis_root=root
    def start_analysis(self,folder,refresh=False):
        try:
            from ArsivAnalizi import CACHE_FILE,OMDB_KEY_FILE,analyze_archive
            from PosterMotoru import load_token
            folder=Path(folder).resolve()
            if not folder.is_dir():raise ValueError('Arşiv klasörü bulunamadı; Arşiv seç ile yeni konum seçin.')
            if getattr(self.owner,'_task',None) is not None:
                self.owner.show_notice('Arşiv kontrolü bekliyor','Devam eden işlem tamamlanınca tekrar deneyin.');return False
            key=load_token(OMDB_KEY_FILE)
            self.owner.statusBar().showMessage('Arşiv analiz ediliyor; dosyalar değiştirilmiyor.')
            self.archive_check_button.setText('Kontrol ediliyor…')
            def completed(result):
                self.archive_check_button.setText('Arşivi kontrol et')
                self.show_analysis(folder,result)
            started=self.owner.run_task(lambda cancel,progress:analyze_archive(folder,cache_path=CACHE_FILE,omdb_key=key,cancel=cancel,progress=progress,refresh=refresh),completed)
            if not started:self.archive_check_button.setText('Arşivi kontrol et')
            return started
        except Exception as exc:
            self.archive_check_button.setText('Arşivi kontrol et')
            self.owner.show_notice('Arşiv kontrolü başlatılamadı',str(exc),'warning');return False
    def show_analysis(self,folder,result):
        self.last_analysis=(folder,result);self.missing_button.setEnabled(any(row.get('missing') and row.get('match_status')=='Eşleşti' for row in result['rows']))
        dialog=W.QWidget()
        layout=W.QVBoxLayout(dialog);layout.setContentsMargins(24,24,24,24);layout.setSpacing(12)
        layout.addWidget(label('Arşiv analizi','section'))
        series=sum(row['kind']=='Dizi' for row in result['rows']);movies=len(result['rows'])-series
        status='Tarama durduruldu; sonuçlar kısmi. ' if result['cancelled'] else ''
        status+=f"{result['video_count']} video · {series} dizi grubu · {movies} film grubu"
        layout.addWidget(label(status,'muted',True));layout.addWidget(label(str(folder),'muted',True))
        view=table(['TÜR','YAPIM','YIL','ÜLKE','IMDb','SEZONLAR','BÖLÜM DURUMU','EKSİK BÖLÜMLER'])
        view.setWordWrap(True);view.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch)
        view.horizontalHeader().setSectionResizeMode(6,W.QHeaderView.ResizeMode.ResizeToContents);view.horizontalHeader().setSectionResizeMode(7,W.QHeaderView.ResizeMode.Stretch)
        for column,width in [(0,75),(2,60),(3,110),(4,130),(5,140)]:view.setColumnWidth(column,width)
        rows=result['rows'];view.setRowCount(len(rows))
        view.cellDoubleClicked.connect(lambda index,column:self.resolve_analysis_match(dialog,folder,rows[index]))
        for index,row in enumerate(rows):
            rating=row['imdb_rating'] or row['imdb_status'] or '—'
            if row['imdb_rating'] and row['imdb_votes']:rating+=' · '+row['imdb_votes']
            seasons=', '.join(f'S{season:02}' for season in row['seasons']) or '—'
            missing=row['missing_text'] or '—'
            if len(missing)>220:missing=missing[:217]+'…'
            values=[row['kind'],row['title'],row['year'] or '—',row['country'] or '—',rating,seasons,row['completeness'],missing]
            for column,value in enumerate(values):
                item=W.QTableWidgetItem(value)
                if column==7:item.setToolTip(row['missing_text'] or 'Eksik bölüm yok.')
                view.setItem(index,column,item)
        view.resizeRowsToContents();layout.addWidget(view,1)
        note='Bölüm verisi TVmaze (CC BY-SA); IMDb puanları OMDb’den alınır. Anahtar yoksa puan gösterilmez, bölüm analizi yine çalışır.'
        if result['imdb_error']:note+=' OMDb: '+result['imdb_error']
        if any(row['candidates'] for row in rows):note+=' Belirsiz dizi eşleşmesini çözmek için ilgili satıra çift tıklayın.'
        if result['warnings']:note+=f" {len(result['warnings'])} çevrimiçi uyarı; mevcut önbellek korunmuştur."
        layout.addWidget(label(note,'muted',True))
        actions=W.QHBoxLayout();actions.addWidget(button('Önbelleği yenile',lambda:self.start_analysis(folder,True)));actions.addWidget(button('Eksik bölümlere bağlantı ara',lambda:self.open_missing_links([rows[i.row()] for i in view.selectionModel().selectedRows()] or rows)));actions.addStretch();layout.addLayout(actions);self.owner.show_auxiliary('Arşiv analizi',dialog)
    def open_integrity(self):
        from DosyaButunluguEkrani import IntegrityPage
        self.owner.show_auxiliary('Dosya bütünlüğü / kopyalar',IntegrityPage(self.owner))

    def open_missing_links(self,rows=None):
        if self.last_analysis is None:
            self.owner.statusBar().showMessage('Önce Arşivi kontrol et ile eksik bölümleri belirleyin.',7000);return
        folder,result=self.last_analysis
        from EksikBolumEkrani import MissingSourcePage
        page=MissingSourcePage(self.owner,result['rows'] if rows is None else rows,lambda:self.show_analysis(folder,result))
        self.owner.show_auxiliary('Eksik bölüm arama',page)

    def resolve_analysis_match(self,dialog,folder,row):
        candidates=row.get('candidates') or []
        if not candidates:return
        options=[]
        for show in candidates:
            country=((show.get('network') or {}).get('country') or (show.get('webChannel') or {}).get('country') or {}).get('name','')
            year=str(show.get('premiered') or '')[:4]
            options.append(f"{show.get('name','?')} · {year or 'yıl bilinmiyor'} · {country or 'ülke bilinmiyor'} · TVmaze {show.get('id')}")
        choice,accepted=W.QInputDialog.getItem(self,'Dizi eşleşmesini doğrula',row['title']+' için doğru yapımı seçin:',options,0,False)
        if not accepted:return
        selected=candidates[options.index(choice)]
        from ArsivAnalizi import CACHE_FILE,select_show
        select_show(CACHE_FILE,row['key'],selected['id'])
        self.start_analysis(folder)
    def show_audit(self,folder,result):
        dialog=W.QDialog(self);dialog.setWindowTitle('Arşiv denetimi');dialog.resize(1050,620)
        layout=W.QVBoxLayout(dialog);layout.setContentsMargins(24,24,24,24);layout.setSpacing(14)
        layout.addWidget(label('Arşiv denetimi','section'))
        status='Tarama durduruldu; bulunanlar kısmi sonuçtur. ' if result['cancelled'] else ''
        status+=f"{result['video_count']} video · {result['subtitle_count']} altyazı · {len(result['findings'])} bulgu"
        layout.addWidget(label(status,'muted',True));layout.addWidget(label(str(folder),'muted',True))
        view=table(['BULGU','DOSYA','AÇIKLAMA']);view.setWordWrap(True)
        view.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch);view.horizontalHeader().setSectionResizeMode(2,W.QHeaderView.ResizeMode.Stretch)
        view.setColumnWidth(0,190);findings=result['findings'];view.setRowCount(len(findings))
        for row,finding in enumerate(findings):
            values=[finding['category'],finding['path'].name,finding['detail']]
            for column,value in enumerate(values):
                item=W.QTableWidgetItem(value);item.setToolTip(str(finding['path']) if column==1 else value);view.setItem(row,column,item)
        view.resizeRowsToContents();layout.addWidget(view,1)
        note='Denetim dosya adlarına dayanır; hiçbir dosya değiştirilmedi.'
        if not findings:note='Bulgu yok. '+note
        layout.addWidget(label(note,'muted',True))
        actions=W.QHBoxLayout();actions.addStretch();actions.addWidget(button('Kapat',dialog.accept,'primary'));layout.addLayout(actions);dialog.exec()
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
                self.rows.append(dict(path=path,base=base,input_root=min(containing,key=lambda p:len(p.parts)) if containing else path.parent,data=__import__('IceriAktarma').name_data(path,'Dizi'),checked=True));known.add(str(path).casefold())
            except Exception as exc:errors.append(path.name+': '+str(exc))
        self.refresh()
        if errors:W.QMessageBox.warning(self,'Eklenemeyen dosyalar','\n'.join(errors))
        if self.poster_auto.isChecked() and paths:
            from PosterEkrani import open_posters
            C.QTimer.singleShot(0,lambda:open_posters(self,True))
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
                    source_root=Path(row.get('input_root',row['path'].parent))
                    if self.in_place.isChecked():root=source_root.parent if self.series_folder.isChecked() else source_root
                    if row.get('auto_import'):
                        profile=dict(self.owner.naming.current(),folder=row.get('auto_folder',self.folder.currentText()),include_series_folder=self.series_folder.isChecked(),include_season_folder=self.season_folder.isChecked())
                        if 'episode' not in profile['fields'] and not all(k in profile['fields'] for k in ('season_code','episode_code')):profile['fields']=['title','episode','episode_title']+[k for k in profile['fields'] if k not in ('title','episode_title','season_code','episode_code')]
                        if 'episode_title' not in profile['fields']:profile['fields'].insert(profile['fields'].index('episode')+1 if 'episode' in profile['fields'] else 0,'episode_title')
                        row['target']=target_for(root/row['path'].name,data,profile,'Dizi')
                        if row.get('import_error'):row['error']=row['import_error']
                    else:row['target']=target_for(root/row['path'].name,data,self.current(),'Dizi').with_name(row['path'].name)
                    if self.in_place.isChecked():
                        row['target']=row['target'].with_name(row['path'].name)
                        row['inplace_root']=source_root
                        row['inplace_destination']=root/row['target'].relative_to(root).parts[0] if self.series_folder.isChecked() else source_root
                    if row['checked']:jobs.append((row['path'],row['target']))
                except Exception as exc:row['error']=str(exc)
                check=W.QTableWidgetItem();check.setFlags(C.Qt.ItemFlag.ItemIsEnabled|C.Qt.ItemFlag.ItemIsSelectable|C.Qt.ItemFlag.ItemIsUserCheckable);check.setCheckState(C.Qt.CheckState.Checked if row['checked'] else C.Qt.CheckState.Unchecked);self.grid.setItem(i,0,check)
                for col,value in [(1,str(row['path'])),(2,str(row['target']) if row['target'] else 'Bilgileri tamamlayın'),(3,row['error'] or ('Zaten aynı' if row['path']==row['target'] else row.get('category','Hazır')))]:
                    item=W.QTableWidgetItem(value);item.setToolTip(value+('\nYıl kaynağı: '+row['year_source'] if col==2 and row.get('year_source') else ''));self.grid.setItem(i,col,item)
                if row['target'] and row['checked']:
                    root=(Path(row.get('input_root',row['path'].parent)).parent if self.series_folder.isChecked() else Path(row.get('input_root',row['path'].parent))) if self.in_place.isChecked() else self.destination_root or row['base']
                    key=str(root);parent=nodes.get(key)
                    if parent is None:parent=W.QTreeWidgetItem(self.tree,[key]);nodes[key]=parent
                    relative=row['target'].relative_to(root)
                    for part in relative.parts:
                        key+='|'+part
                        if key not in nodes:nodes[key]=W.QTreeWidgetItem(parent,[part])
                        parent=nodes[key]
            self.tree.expandAll();errors=validate(jobs)
            if not self.rows:W.QTreeWidgetItem(self.tree,['Dosya eklediğinizde klasör ağacı burada görünür.'])
            if hasattr(self,'notice'):self.notice.setText(errors[0] if errors else 'Hedef klasör ve bölüm adlarını ağaçta kontrol edin; taşıma son onaydan sonra yapılır.')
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
        mode=combo(FOLDERS);mode.setCurrentText(row.get('auto_folder',self.folder.currentText()));layout.addRow('Klasör düzeni',mode)
        fieldlabels={}
        for key in (['title','season','number','number_last','episode_title','start_year','end_year','season_first','season_last'] if row.get('auto_import') else ['title','season','start_year','end_year','season_first','season_last']):
            control=W.QLineEdit(row['data'].get(key,'') or (row['data'].get('year','') if key=='start_year' else ''));controls[key]=control;fieldlabels[key]=label(LABELS[key],'muted');layout.addRow(fieldlabels[key],control)
        def mode_changed():
            single=mode.currentText()==SINGLE_FOLDER
            for key in controls:
                shown=not single or key in ['title','start_year'] or (row.get('auto_import') and key in ['season','number','number_last','episode_title'])
                controls[key].setVisible(shown);fieldlabels[key].setVisible(shown)
            fieldlabels['start_year'].setText('Dizi yılı' if single else LABELS['start_year'])
        mode.currentTextChanged.connect(mode_changed);mode_changed()
        layout.addRow(button('Bilgileri uygula',dialog.accept,'primary'))
        if dialog.exec()==W.QDialog.DialogCode.Accepted:
            single=mode.currentText()==SINGLE_FOLDER
            changes={k:v.text().strip() for k,v in controls.items() if (not single or k in ['title','start_year'] or row.get('auto_import')) and v.text().strip()!=str(original.get(k,''))}
            if single and 'start_year' in changes:changes['year']=changes['start_year']
            for target in targets:
                target['data'].update(changes)
                if changes:target.pop('import_error',None)
                if target.get('auto_import'):target['auto_folder']=mode.currentText()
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
        self.extras={k:v for k,v in p.items() if k in ['root_template','season_template','special_template','series_matches']};self.folder.setCurrentText(p['folder']);defaults=self.folder_layer_defaults(p['folder']);self.set_folder_layers(p.get('include_series_folder',defaults[0]),p.get('include_season_folder',defaults[1]));self.subtitles.setChecked(p.get('include_subtitles',False));self.refresh()
    def templates(self):
        dialog=W.QDialog(self);dialog.setWindowTitle('Klasör düzeni');layout=W.QVBoxLayout(dialog);layout.setContentsMargins(24,24,24,24);layout.setSpacing(14)
        from KlasorSablonlari import template_controls
        controls=template_controls(layout,self.extras)
        layout.addWidget(button('Klasör düzenini uygula',dialog.accept,'primary'))
        if dialog.exec()==W.QDialog.DialogCode.Accepted:
            self.extras.update({k:v.text().strip() for k,v in controls.items()});self.folder.setCurrentText('Özel şablon');self.refresh()
    def save_profile(self):
        from Profiller import save_profiles,DEFAULTS
        from ModernArayuz import PROFILE_FILE
        name=self.profiles.currentText().strip()
        if not name:return
        if name in self.owner.naming.profiles and not self.owner.confirm('Ortak profil güncellensin mi?',name+' profilinin klasör ayarları değişecek; isimlendirme alanları korunacak.'):return
        try:
            profiles=dict(self.owner.naming.profiles);p=dict(profiles.get(name,DEFAULTS['Dizi']));p.update(self.extras,folder=self.folder.currentText(),include_series_folder=self.series_folder.isChecked(),include_season_folder=self.season_folder.isChecked(),include_subtitles=self.subtitles.isChecked());profiles[name]=p;save_profiles(PROFILE_FILE,profiles);self.owner.naming.profiles=profiles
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
    def choose_in_place_journal(self):
        name,_=W.QFileDialog.getOpenFileName(self,'Yerinde düzenleme günlüğü seçin',str(BASE/'Raporlar'),'Yerinde düzenleme (MediAsist_Yerinde_*.json)')
        if name:
            self.last_in_place=Path(name);self.undo_in_place_button.setEnabled(True);self.undo_in_place()

    def undo_in_place(self):
        if not self.last_in_place:return
        if not self.owner.confirm('Yerinde düzenleme geri alınsın mı?','Dosyalar ve dizi klasörü önceki adlarına döndürülecek. Mevcut dosyaların üzerine yazılmaz.'):return
        from YerindeArsiv import undo_in_place
        def completed(result):
            self.owner.files_moved(result['moved'])
            old_root,new_root=result['root_rename']
            for page in (self.owner.naming,self):
                for row in page.rows:
                    if row['path'].is_relative_to(old_root):row['path']=new_root/row['path'].relative_to(old_root)
                    if Path(row.get('input_root',row['path'].parent))==old_root:row['input_root']=new_root
                page.refresh()
            self.last_in_place=None;self.undo_in_place_button.setEnabled(False)
            self.owner.statusBar().showMessage('Yerinde düzenleme geri alındı.',7000)
        self.owner.run_task(lambda cancel,progress:undo_in_place(self.last_in_place,BASE/'Raporlar',cancel,progress),completed)

    def apply(self):
        from Profiller import validate,execute
        try:
            selected,jobs=self.jobs()
            if self.in_place.isChecked():
                from YerindeArsiv import prepare,execute_in_place
                roots={r['inplace_root'] for r in selected};destinations={r['inplace_destination'] for r in selected}
                if len(roots)!=1 or len(destinations)!=1:raise ValueError('Yerinde düzenlemede tek bir dizi klasörü ve tek hedef dizi adı seçin.')
                root,new_root,_,_=prepare(next(iter(roots)),next(iter(destinations)),jobs)
                if not self.owner.show_plan('Aynı klasörde düzenle · son kontrol',[(root,new_root),*jobs],True):return
                completed_ids={id(row) for row in selected}
                def completed(result):
                    self.owner.files_moved(result['moved'])
                    for page in (self.owner.naming,self):
                        for row in page.rows:
                            if row['path'].is_relative_to(root):row['path']=new_root/row['path'].relative_to(root)
                            if Path(row.get('input_root',row['path'].parent))==root:row['input_root']=new_root
                    self.rows=[row for row in self.rows if id(row) not in completed_ids];self.last_in_place=result['journal'];self.undo_in_place_button.setEnabled(True);self.refresh()
                    self.owner.statusBar().showMessage('Aynı klasörde düzenlendi. Günlük: '+str(result['journal']),10000)
                self.owner.run_task(lambda cancel,progress:execute_in_place(root,new_root,jobs,BASE/'Raporlar',cancel,progress),completed)
                return
            errors=validate(jobs)
            if errors:raise ValueError('\n'.join(errors))
            if not any(s!=t for s,t in jobs):return
            if not self.owner.show_plan('Arşiv düzeni · son hedef ve ad kontrolü',jobs,True):return
            completed_ids={id(row) for row in selected if row['path']!=row['target']}
            def done(result):
                moved_targets={str(t) for _,t in result['moved']}
                self.rows=[row for row in self.rows if not (id(row) in completed_ids and str(row['path']) in moved_targets)]
                self.refresh()
            self.owner.run_file_jobs(jobs,done)
        except Exception as exc:W.QMessageBox.warning(self,'Taşıma durduruldu',str(exc))

class ReviewPage(W.QWidget):
    def __init__(self,owner):
        super().__init__(); self.owner=owner; self.reviews=[]; self.entries=[]; self.session=None; self.visited=[]; self.finished=False; self.displayed=-1; self.baseline=''; self.loading=False; self.session_dirty=False
        install_manual_rules()
        layout=W.QVBoxLayout(self); layout.setContentsMargins(0,12,0,0); layout.setSpacing(14)
        top=W.QHBoxLayout(); top.addWidget(label('Türkçe yazım ve onarım','section')); top.addStretch(); top.addWidget(button('Word bağlantısını kontrol et',self.diagnose)); top.addWidget(button('SRT seç ve yerel denetle',self.local,'primary')); layout.addLayout(top)
        layout.addWidget(label('Dahili denetim çevrimdışı çalışır; Word gerektirmez. İsterseniz Word ile ek denetim de yapabilirsiniz.','muted',True))
        bar=W.QHBoxLayout()
        for text,fn in [('Word CSV aç',self.csv),('Word ile ek denetim',self.word),('İncelemeye devam et',self.resume),('İlerlemeyi kaydet',lambda:self.persist(False))]: bar.addWidget(button(text,fn))
        bar.addStretch(); layout.addLayout(bar)
        self.detailed=W.QCheckBox('Ayrıntılı Word dilbilgisi taraması (daha yavaş)'); layout.addWidget(self.detailed)
        self.grid=table(['DOSYA / BLOK','İFADE','KATEGORİ','KARAR']); self.grid.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch); self.grid.setColumnWidth(0,230); self.grid.setColumnWidth(2,260); self.grid.setMinimumHeight(150); self.grid.currentCellChanged.connect(self.select); layout.addWidget(self.grid,1)
        self.counter=label('Henüz inceleme yok.','muted'); layout.addWidget(self.counter)
        split=W.QHBoxLayout(); original,ol=card(); edited,el=card(); ol.addWidget(label('KAYNAK CÜMLE','eyebrow')); el.addWidget(label('SONUÇ / ELLE DÜZENLEME','eyebrow'))
        self.original=W.QTextEdit(); self.original.setReadOnly(True); self.edited=W.QTextEdit(); self.original.setMaximumHeight(130); self.edited.setMaximumHeight(130); ol.addWidget(self.original); el.addWidget(self.edited); split.addWidget(original); split.addWidget(edited); layout.addLayout(split)
        self.choices=combo([]); self.choices.setEditable(True); self.choices.currentTextChanged.connect(self.preview); layout.addWidget(self.choices)
        self.note=label('Onaylanan düzeltmeler kaynak SRT dosyasına uygulanabilir; bekleyen öneriler değiştirilmez.','muted',True); layout.addWidget(self.note)
        actions=W.QGridLayout()
        for index,(text,fn) in enumerate([('← Önceki',lambda:self.move(-1)),('Kabul',lambda:self.decide('Kabul')),('Reddet',lambda:self.decide('Reddet')),('Beklet',lambda:self.decide('Beklet')),('Cümleyi elle onayla',self.manual),('Sonraki →',lambda:self.move(1))]): actions.addWidget(button(text,fn),index//3,index%3)
        layout.addLayout(actions)
        actions.addWidget(button('Onayla ve uygula',self.export,'primary',tooltip='Onaylanan yazım düzeltmelerini özgün SRT dosyasına kaydeder; ayrı SRT oluşturmaz.'),2,2)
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
        paths,_=W.QFileDialog.getOpenFileNames(self,'Dahili Türkçe denetim için SRT seçin','','SRT (*.srt)')
        if not paths:return
        def work(cancel,progress):
            from OnarmaOnizleme import Review
            reviews=[]
            for index,path in enumerate(paths):
                if cancel.is_set():break
                progress(f'Dahili Türkçe denetim {index+1}/{len(paths)}: '+Path(path).name)
                reviews.append(Review.load(path))
            return reviews
        self.owner.run_task(work,lambda reviews:self.replace(reviews) if reviews else None)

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
            self.note.setText(('Durduruldu; tamamlanan dosyalar alındı. ' if result['cancelled'] else 'Denetim tamamlandı. ')+str(result.get('report') or 'Tamamlanan dosya yok.')+'\n'+'\n'.join(result.get('errors',[])))
        self.owner.run_task(lambda cancel,progress:inspect_word_files(paths,cancel,progress,detailed),done)

    def export(self):
        if not self.reviews or not self.guard() or not self.persist():return
        if not self.owner.confirm('Yazım düzeltmelerini kaynak SRT\'ye uygula',
            f'{len(self.reviews)} kaynak SRT dosyasına onaylanmış düzeltmeler yazılacak. '
            'Ayrı bir SRT üretilmeyecek. Bekleyen ve reddedilen öneriler uygulanmayacak. Devam?'):
            return
        def work(cancel,progress):
            from AltyaziYazimKayit import apply_review_to_source
            outcomes=[]
            for index,review in enumerate(self.reviews):
                if cancel.is_set():break
                progress(f'Yazım düzeltmeleri yazılıyor {index+1}/{len(self.reviews)}: '+review.path.name)
                try:
                    apply_review_to_source(review)
                    outcomes.append((str(review.path),True,''))
                except Exception as exc:
                    outcomes.append((str(review.path),False,str(exc)))
            return outcomes
        def finished(outcomes):
            from OnarmaOnizleme import Review
            saved={Path(p).resolve() for p,ok,_ in outcomes if ok}
            studio=getattr(self,'studio_page',self.owner.studio)
            if studio.path and studio.path.resolve() in saved:
                studio.load_path(studio.path)
            if saved:
                refreshed=[]
                for review in self.reviews:
                    try:refreshed.append(Review.load(review.path))
                    except Exception:pass
                self.replace(refreshed)
            report='\n'.join(Path(path).name+(': Kaydedildi' if ok else ': HATA: '+error)
                             for path,ok,error in outcomes)
            W.QMessageBox.information(self,'Yazım düzeltmeleri',report or 'Hiçbir dosya değişmedi.')
        self.owner.run_task(work,finished)

class MKVPage(W.QWidget):
    def __init__(self,owner):
        super().__init__(); self.owner=owner; self.jobs=[]; self.folder=None
        layout=W.QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.setSpacing(14)
        layout.addWidget(label('MKV Merkezi','title')); layout.addWidget(label('Ses, video ve altyazı parçalarını seçin.','muted'))
        file_entry=W.QHBoxLayout()
        self.add_button=button('Dosya / klasör / ZIP / RAR ekle',self.add,'primary');file_entry.addWidget(self.add_button);file_entry.addStretch();layout.addLayout(file_entry)
        actions=W.QHBoxLayout(); actions.addWidget(button('Listeyi temizle',self.clear_list,tooltip='Eklenen dosyaları yalnız listeden çıkarır ve bekleyen işlem planını kapatır. Diskteki kaynak dosyaları silmez.')); self.clean_button=button('Onayla ve uygula',self.clean,'primary',tooltip='Hazır durumundaki dosyaların ses ve altyazı planını son onayla uygular. Kalıcı yedek tercihi Ayarlar’dadır.'); actions.addWidget(button('Durdur',owner.stop_task)); actions.addStretch()
        f,fl=card(); fl.addWidget(label('İşlenecek MKV dosyaları','section'));fl.addLayout(actions); self.grid=table(['DOSYA','KORUNACAK','ÇIKARILACAK','VARSAYILAN','DURUM']);self.grid.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch);self.grid.setColumnWidth(4,180);self.grid.setMinimumHeight(130);self.grid.setMaximumHeight(190);fl.addWidget(self.grid);layout.addWidget(f)
        from MKVParcaSecimi import TrackController
        self.track_controller=TrackController(self,layout)
        from MKVOnayPaneli import InlineConfirmation
        self.confirmation=InlineConfirmation(self,layout)
        from MKVDisAktarimEkrani import install as install_media_exports
        install_media_exports(self,layout)
        self.path=label('Bir arşiv klasörü seçin.','muted',True);layout.addWidget(self.path)
        layout.addWidget(label('Belirsiz dil etiketlerini işlem öncesi kontrol edin.','muted',True))
    def clear_list(self):
        if self.owner._task is not None:
            self.owner.statusBar().showMessage('Listeyi boşaltmadan önce devam eden işlemi durdurun veya bitmesini bekleyin.',7000);return
        self.confirmation.cancel();self.show_jobs([]);self.folder=None;self.path.setText('Bir arşiv klasörü seçin.')
        from IceriAktarma import cleanup_unused_staging
        cleanup_unused_staging(self.owner)
        self.owner.statusBar().showMessage('Liste boşaltıldı. Diskteki kaynak dosyalar korunuyor.',7000)

    def add(self):
        from MedyaSecimi import choose_media
        choose_media(self.owner,'MKV Merkezi')
    def add_paths(self,paths,origins=None):
        from IslemUyarlari import mkv_scan_paths
        known={str(j['path']).casefold() for j in self.jobs}
        paths=[Path(p) for p in paths if str(p).casefold() not in known]
        if not paths:return
        previous=list(self.jobs)
        self.show_jobs(previous+[dict(path=p,state='İnceleniyor…') for p in paths])
        origins={str(Path(path).resolve()).casefold():origin for path,origin in (origins or {}).items()}
        def done(jobs):
            for job in jobs:
                origin=origins.get(str(Path(job['path']).resolve()).casefold())
                if origin:job['origin']=origin
            self.show_jobs(previous+jobs)
        self.owner.run_task(lambda cancel,progress:mkv_scan_paths(paths,cancel,progress),done)
    def scan(self):
        path=W.QFileDialog.getExistingDirectory(self,'Arşiv klasörü')
        if path:self.scan_path(Path(path))
    def scan_path(self,path):
        self.folder=path;self.path.setText(str(path));self.jobs=[];self.grid.setRowCount(0);self.owner.run_task(lambda cancel,progress:mkv_scan(path,cancel,progress),self.show_jobs)
    def show_jobs(self,jobs):
        self.jobs=jobs;self.grid.setRowCount(len(jobs))
        for i,j in enumerate(jobs):
            audio=[t for t in j.get('data',{}).get('tracks',[]) if t.get('type')=='audio'];audio_kept=j.get('audio_kept',audio)
            keep_text=f"{len(audio_kept)} ses · {len(j.get('kept',[]))+bool(j.get('embed_subtitle'))} altyazı";remove_text=f"{len(audio)-len(audio_kept)} ses · {len(j.get('removed',[]))} altyazı"
            for col,value in enumerate([j['path'].name,keep_text,remove_text,'Türkçe' if j.get('default_id') is not None else 'Yok',j['state']]):
                item=W.QTableWidgetItem(value);item.setToolTip(str(j['path']) if col==0 else value);self.grid.setItem(i,col,item)
        if jobs and self.grid.currentRow()<0:self.grid.setCurrentCell(0,0)
        self.track_controller.show_current()
    def clean(self):
        ready=[j for j in self.jobs if j['state']=='Hazır']
        if not ready:self.owner.statusBar().showMessage('İşlenecek hazır dosya yok.',6000);return
        self.confirmation.show(ready)

class RecoveryPage(W.QWidget):
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.findings=[];self.folder=None
        layout=W.QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(18);layout.addWidget(label('Kurtarma Merkezi','title'));layout.addWidget(label('Yedekleri inceleyin ve güvenle geri yükleyin.','muted'))
        file_entry=W.QHBoxLayout();self.scan_button=button('Klasör seç ve tara',self.scan,'primary',tooltip='Seçtiğiniz klasördeki yedekleri ve yarım kalmış MKV işlemlerini dosyaları değiştirmeden tarar.');file_entry.addWidget(self.scan_button);file_entry.addStretch();layout.addLayout(file_entry)
        bar=W.QHBoxLayout();bar.addWidget(button('Seçili yedeği önizle / geri yükle',self.restore));bar.addStretch()
        f,fl=card();fl.addWidget(label('Yedekler ve kurtarma sonuçları','section'));fl.addLayout(bar);self.grid=table(['DOSYA','TÜR','BOYUT','KURTARMA DURUMU','MKV YAPISI','V / S / A','AÇIKLAMA']);self.grid.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch);self.grid.setColumnWidth(3,210);self.grid.setMinimumHeight(200);fl.addWidget(self.grid);layout.addWidget(f,2)
        logbar=W.QHBoxLayout();logbar.addWidget(label('İşlem geçmişi','section'));logbar.addStretch();logbar.addWidget(button('İşlem günlüklerini göster',self.history));logbar.addWidget(button('Taşımayı / adlandırmayı geri al',self.undo_move));layout.addLayout(logbar)
        self.history_search=W.QLineEdit();self.history_search.setPlaceholderText('İşlem geçmişinde ara (dosya, hata, hedef…)');self.history_search.setClearButtonEnabled(True)
        self.history_search.setToolTip('Yalnızca görünümü filtreler; kayıt dosyalarını değiştirmez.')
        self._history_text='';self.history_search.textChanged.connect(self.filter_history);layout.addWidget(self.history_search)
        self.logs=W.QTextEdit();self.logs.setReadOnly(True);self.logs.setPlaceholderText('Eski ve yeni işlem günlükleri burada gösterilir.');layout.addWidget(self.logs,1)
        self.report=label('Kurtarma taraması salt okunurdur.','muted',True);layout.addWidget(self.report)
    def scan(self):
        path=W.QFileDialog.getExistingDirectory(self,'Kurtarma tarama klasörü')
        if path:self.scan_path(Path(path))
    def scan_path(self,path):
        self.folder=path;self.findings=[];self.grid.setRowCount(0)
        def work(cancel,progress):
            from KurtarmaV2 import scan,save_report
            progress('Kurtarma kalıntıları ve MKV yapıları inceleniyor...');findings=scan(path,cancel,progress);return findings,save_report(path,findings)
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
            progress('Yedek yapısı ve SHA-256 hesaplanıyor...');return preview(path,cancel)
        def done(plan):
            text=f"Yedek: {plan['backup']}\nHedef: {plan['destination']}\nBoyut: {plan['size']} bayt\nSHA-256: {plan['sha256']}\n\nYedek korunur; mevcut hedefin üzerine yazılmaz. MKV yapısı okunmuştur, tüm medya oynatılarak doğrulanmamıştır."
            if not self.owner.confirm('Geri yükleme önizlemesi',text):return
            if not self.owner.confirm('Son onay','Yedeğin doğrulanan kopyası hedefe yayımlansın mı?'):return
            def restore_work(cancel,progress):
                from KurtarmaGuvenli import restore
                progress('Yedek kopyalanıyor ve SHA-256 doğrulanıyor...');return restore(plan,cancel)
            self.owner.run_task(restore_work,lambda target:W.QMessageBox.information(self,'Kurtarma tamamlandı','Kopya doğrulandı. Yedek korundu.\n'+str(target)))
        self.owner.run_task(work,done)
    def undo_move(self):
        name,_=W.QFileDialog.getOpenFileName(self,'Geri alınacak işlem günlüğü',str(BASE/'Raporlar'),'MediAsist günlüğü (MediAsist_*.jsonl)')
        if not name:return
        from GecmisIslem import undo_plan
        def done(jobs):
            if not jobs:W.QMessageBox.information(self,'Geri alma','Geri alınacak tamamlanmış taşıma bulunamadı.');return
            if self.owner.show_plan('Doğrulanmış geçmiş işlemi geri al',jobs,True):self.owner.run_file_jobs(jobs,lambda result:self.history())
        self.owner.run_task(lambda cancel,progress:undo_plan(name,cancel,progress),done)

    def show_history(self,text):
        self._history_text=text
        self.filter_history()

    def filter_history(self,*_):
        def search_key(value):return value.casefold().replace('\u0307','').replace('ı','i')
        term=search_key(self.history_search.text().strip())
        if not term:self.logs.setPlainText(self._history_text);return
        matches=[line for line in self._history_text.splitlines() if term in search_key(line)]
        self.logs.setPlainText('\n'.join(matches) if matches else 'Aramaya uygun işlem kaydı bulunamadı.')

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
        self.owner.run_task(work,self.show_history)

def wire_naming(page):
    """Add V24 analysis and title controls to the existing Qt profile screen."""
    from ModernArayuz import ActionGrid
    bar=ActionGrid([])
    commands=[('Analiz et',lambda:analyze_names(page),'primary'),('TMDB / IMDb ile bul',lambda:search_name(page),None),('İç başlığı eşitle',lambda:sync_titles(page),None),('Dizi eşleştir',lambda:match_series(page),None),('Analiz ve yayıncı ayarları',lambda:analysis_settings(page),None),('Profil biçimine dön',lambda:profile_format(page),None)]
    page.command_buttons={};page.command_grid=bar;page.toolbar_controls=[]
    for i,(text,fn,role) in enumerate(commands):
        control=button(text,fn,role);
        if text=='Analiz et':
            control.setText('Bölüm ve teknik bilgileri bul');control.setAccessibleName(control.text());control.setToolTip('İşaretli videoların çözünürlük, ses ve kodlama bilgilerini okur; dizilerde bölüm adını çevrimiçi arar. Yeni adları önizlemeye hazırlar. Dosya adı ancak Onayla ve uygula ile değiştirilir.')
        page.command_buttons[text]=control;page.toolbar_controls.append(control)
    bar.set_controls(page.toolbar_controls)
    toggle=button('Tümünü seç / kaldır',lambda:toggle_all(page))
    controls=list(page.file_actions.controls);controls.insert(2,toggle);page.file_actions.set_controls(controls)
    page.command_buttons['Tümünü seç / kaldır']=toggle
    page.file_tools_layout.insertLayout(1,bar)
    page.file_tools_layout.insertWidget(2,label('Bölüm ve teknik bilgileri bul: işaretli videoları inceler, dizilerde bölüm adını internetten arar ve yeni ad önizlemesini doldurur. Değişiklikleri Onayla ve uygula ile kaydedersiniz.','muted',True))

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
    from VideoBilgisi import SOURCES
    dialog=W.QDialog(page);dialog.setWindowTitle('Analiz ve yayıncı ayarları')
    layout=W.QVBoxLayout(dialog);layout.setContentsMargins(26,26,26,26);layout.setSpacing(14)
    layout.addWidget(label('Ad analizi, yayıncı ve kaynak','section'))
    layout.addWidget(label('Analiz tercihlerini kaydedin; isterseniz seçili dosyaların boş yayıncı ve kaynak alanlarını aynı pencereden doldurun. Asıl dosyalar değişmez.','muted',True))
    exact=W.QCheckBox('Profil yerine klasik noktalı ad biçimini kullan')
    exact.setChecked(page.extras.get('analysis_exact',False));layout.addWidget(exact)
    layout.addWidget(label('Eksik kaynak türü için varsayılan','muted'))
    rip=combo(['Bilinmiyor / Ekleme',*SOURCES]);rip.setCurrentText(page.extras.get('analysis_source','Bilinmiyor / Ekleme'));layout.addWidget(rip)
    publisher=W.QLineEdit(page.extras.get('last_publisher',''));publisher.setPlaceholderText('Eksik yayıncı için değer (ör. PSA)');publisher.setObjectName('publisher_value');layout.addWidget(publisher)
    apply_missing=W.QCheckBox('Seçili dosyalardaki boş yayıncı / kaynak alanlarını da doldur')
    apply_missing.setEnabled(any(r['checked'] for r in page.rows));layout.addWidget(apply_missing)
    layout.addWidget(button('Ayarları uygula',dialog.accept,'primary'))
    if dialog.exec()!=W.QDialog.DialogCode.Accepted:return
    value=publisher.text().strip()
    try:
        from Profiller import component
        if value:component(value)
    except ValueError as exc:
        W.QMessageBox.warning(page,'Geçersiz yayıncı',str(exc));return
    try:
        if apply_missing.isChecked():fill_missing_source(page,value,rip.currentText() if rip.currentIndex()>0 else '')
    except ValueError as exc:
        W.QMessageBox.warning(page,'Önizleme güncellenmedi',str(exc));return
    page.extras.update(analysis_exact=exact.isChecked(),analysis_source=rip.currentText(),last_publisher=value)
    page.owner.statusBar().showMessage('Analiz ve yayıncı ayarları güncellendi. Yeni adları önizlemede kontrol edin.',7000)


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
            changes={field:text for field,text in updates.items() if text and (not row['data'].get(field) or field in ('season_first','season_last'))}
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
        page.owner.statusBar().showMessage(f'{count} dosyada yıl bilgileri güncellendi; sezonlar kendi yayın tarihlerine göre ayrıldı. Klasör ağacını kontrol edin.',12000)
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
    layout.addWidget(label('Arama sonuçlarını kontrol edin. Kısaltmalar birden fazla diziye ait olabilir; kanal ve başlangıç tarihine göre doğru kaydı seçin.','muted',True))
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
        progress('Dizi kayıtları aranıyor: '+title);return search_series(title,allow_suggestions=True)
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
    """Compatibility entry point; all related controls share one dialog."""
    analysis_settings(page)


def fill_missing_source(page, value, source):
    updates=[]
    for original in page.rows:
        row=copy.deepcopy(original)
        if not row['checked']:continue
        missing_group=not row['data'].get('group');missing_rip=not row['data'].get('source')
        if missing_group and value:row['data']['group']=value
        if missing_rip and source:row['data']['source']=source
        if row.get('override_filename'):
            filename=row['override_filename']
            if value and missing_group:filename=Path(filename).stem+'-'+value+Path(filename).suffix
            if source and missing_rip:
                from VideoBilgisi import replace_preview_source
                filename=replace_preview_source(filename,source)
            row['override_filename']=filename
        updates.append((original,row))
    for original,row in updates:original.update(row)
    page.refresh()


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
            progress('İç başlık: '+path.name);result.append(path.name+': '+esitle(path,log_enabled=page.owner.preferences['mkv_log']))
        return result
    page.owner.run_task(work,lambda result:W.QMessageBox.information(page,'İç başlık sonucu','\n'.join(result)))
