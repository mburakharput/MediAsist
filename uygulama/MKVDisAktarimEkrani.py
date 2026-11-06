"""Explicit top-level MKV extraction, merge and clip controls."""
from pathlib import Path
from PySide6 import QtCore as C
from PanelWidgets import W
from ModernArayuz import label, button, combo, table, ActionGrid
from MedyaDisAktarim import probe, FORMATS, CLIPS, extract, merge, clip, TEXT_SUBTITLES

KIND={'audio':'Ses','video':'Görüntü','subtitle':'Altyazı'}


def install(page,layout):
    frame=W.QWidget()
    row=W.QHBoxLayout(frame);row.setContentsMargins(0,0,0,0);row.setSpacing(8)
    page.clean_tracks_button=button('Altyazı izlerini temizle',lambda:cleaning_plan(page),tooltip='Seçilen MKV dosyasındaki altyazı izlerini kaldırma planını açar; uygulamak için onay gerekir.')
    page.extract_menu_button=button('Parçayı dışa aktar',lambda:inspect_then(page,extraction_dialog),tooltip='Seçili ses, görüntü veya altyazı izini ayrı dosyaya çıkarır.')
    row.addWidget(page.clean_tracks_button);row.addWidget(page.extract_menu_button)
    page.merge_tracks_button=button('Parçaları birleştir',lambda:inspect_then(page,merge_dialog),tooltip='Seçtiğiniz dosyalardaki ses, görüntü ve altyazı parçalarından yeni MKV oluşturun.')
    page.clip_button=button('Video kesiti al',lambda:inspect_then(page,clip_dialog),tooltip='Başlangıç ve bitiş zamanı seçerek yeni MP4, MKV veya WebM kaydedin.')
    row.addWidget(page.merge_tracks_button);row.addWidget(page.clip_button);row.addStretch()
    # Keep the primary media workflows above the file queue so they are discoverable.
    page.operation_tabs=W.QTabWidget()
    tasks=[
        ('Ayıkla','Listeden dosyayı seçin; altyazı izlerini temizleyin veya seçilen parçayı dışa aktarın.',page.extract_menu_button),
        ('Birleştir','Listeden başlangıç dosyasını seçin; diğer dosyaları ekleyip aktarılacak izleri işaretleyin.',page.merge_tracks_button),
        ('Kesit al','Listeden videoyu seçin; başlangıç, bitiş ve çıktı biçimini belirleyin.',page.clip_button),
    ]
    for title,description,control in tasks:
        row.removeWidget(control)
        tab=W.QWidget();body=W.QVBoxLayout(tab)
        body.addWidget(label(description,'muted',True))
        if title=='Ayıkla':
            row.removeWidget(page.clean_tracks_button)
            buttons=W.QHBoxLayout()
            buttons.addWidget(page.clean_tracks_button)
            buttons.addWidget(page.extract_menu_button)
            buttons.addStretch()
            body.addLayout(buttons)
        else:
            body.addWidget(control,0,C.Qt.AlignmentFlag.AlignLeft)
        page.operation_tabs.addTab(tab,title)
    frame.deleteLater()
    layout.insertWidget(0,page.operation_tabs)
    page.track_controller.grid.cellDoubleClicked.connect(lambda *_:inspect_then(page,extraction_dialog))


def selected_path(page):
    row=page.grid.currentRow()
    if not 0<=row<len(page.jobs):
        raise ValueError('Önce üstteki listeden bir medya dosyası seçin.')
    return Path(page.jobs[row]['path'])


def cleaning_plan(page):
    # Existing automatic/manual subtitle cleaning and confirmation stay unchanged.
    page.track_controller.frame.show()
    page.track_controller.show_current()
    page.track_controller.frame.setFocus()
    page.owner.statusBar().showMessage('Mevcut altyazı temizleme planı aşağıda. Korunacak izleri kontrol edip Onayla ve uygula ile devam edin.',10000)


def inspect_then(page,show):
    try:path=selected_path(page)
    except Exception as exc:W.QMessageBox.information(page,'Dosya seçimi',str(exc));return
    page.owner.run_task(lambda cancel,progress:probe(path,cancel),lambda data:show(page,path,data))


def dialog_base(page,title):
    dialog=W.QDialog(page);dialog.setWindowTitle(title);dialog.resize(780,560)
    layout=W.QVBoxLayout(dialog);layout.setContentsMargins(18,18,18,18);layout.setSpacing(10)
    layout.addWidget(label(title,'section'))
    return dialog,layout


def describe(track):
    tags=track.get('tags',{})
    return ' · '.join(str(value) for value in (KIND.get(track.get('codec_type'),track.get('codec_type')),track['index'],track.get('codec_name'),tags.get('language'),tags.get('title')) if value is not None and value!='')


def output_target(dialog,path,suffix,tag):
    suggested=path.with_name(path.stem+'.'+tag+'.'+suffix)
    name,_=W.QFileDialog.getSaveFileName(dialog,'Yeni çıktı dosyası',str(suggested),'Medya (*.'+suffix+')')
    if not name:return None
    target=Path(name)
    if target.suffix.lower()!='.'+suffix:target=Path(str(target)+'.'+suffix)
    return target


def start(page,dialog,work):
    dialog.accept()
    page.owner.run_task(work,lambda target:page.owner.statusBar().showMessage('Yeni dosya kaydedildi: '+str(target),15000))


def extraction_dialog(page,path,data):
    tracks=[s for s in data['streams'] if s.get('codec_type') in FORMATS]
    if not tracks:W.QMessageBox.information(page,'Parça yok','Ayıklanabilecek ses, görüntü veya altyazı parçası bulunamadı.');return
    dialog,layout=dialog_base(page,'Parçayı ayrı dosyaya çıkar')
    layout.addWidget(label(path.name,'muted',True))
    choices=combo([describe(s) for s in tracks]);layout.addWidget(label('Çıkarılacak parça','muted'));layout.addWidget(choices)
    job=page.track_controller.current()
    row=page.track_controller.grid.currentRow()
    if job:
        from MKVParcaSecimi import displayed_tracks
        displayed=displayed_tracks(job)
        if 0<=row<len(displayed):
            kind=displayed[row].get('type');kind='subtitle' if kind=='subtitles' else kind
            ordinal=sum(('subtitle' if item.get('type')=='subtitles' else item.get('type'))==kind for item in displayed[:row])
            matching=[i for i,item in enumerate(tracks) if item['codec_type']==kind]
            if ordinal<len(matching):choices.setCurrentIndex(matching[ordinal])
    formats=combo([]);layout.addWidget(label('Çıktı biçimi','muted'));layout.addWidget(formats)
    def refresh(*_):
        selected=tracks[choices.currentIndex()];kind=selected['codec_type']
        names=list(FORMATS[kind])
        if kind=='subtitle' and selected.get('codec_name') not in TEXT_SUBTITLES:names=['Özgün altyazı']
        formats.clear();formats.addItems(names)
    choices.currentIndexChanged.connect(refresh);refresh()
    layout.addWidget(label('Özgün biçim yeniden kodlama yapmaz. Görüntü tabanlı altyazılar metne çevrilmez. SRT / VTT aktarımı ASS efektlerini korumayabilir. Kaynak video değiştirilmez.','muted',True))
    layout.addStretch()
    def apply():
        selected=tracks[choices.currentIndex()];name=formats.currentText()
        suffix=FORMATS[selected['codec_type']][name][0]
        target=output_target(dialog,path,suffix,'parca-'+str(selected['index']))
        if target:start(page,dialog,lambda cancel,progress:extract(path,selected['index'],name,target,cancel,progress))
    layout.addLayout(ActionGrid([button('Vazgeç',dialog.reject),button('Parçayı dışa aktar',apply,'primary')]))
    dialog.exec()


def merge_dialog(page,path,data):
    dialog,layout=dialog_base(page,'Seçilen parçaları yeni MKV’de birleştir')
    layout.addWidget(label('Yalnız işaretli ses, görüntü ve altyazı izleri aktarılır. Kaynaklar değişmez. Gömülü font / dosya ekleri bu plana dahil değildir.','muted',True))
    records=[]
    view=table(['EKLE','DOSYA','PARÇA']);view.setColumnWidth(0,55);view.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch);layout.addWidget(view,1)
    def add(source,info):
        known={(str(p),s['index']) for p,s in records}
        for track in info['streams']:
            if track.get('codec_type') not in KIND or (str(source),track['index']) in known:continue
            row=view.rowCount();view.insertRow(row);item=W.QTableWidgetItem();item.setFlags(C.Qt.ItemFlag.ItemIsEnabled|C.Qt.ItemFlag.ItemIsUserCheckable);item.setCheckState(C.Qt.CheckState.Checked);view.setItem(row,0,item)
            view.setItem(row,1,W.QTableWidgetItem(source.name));view.item(row,1).setToolTip(str(source));view.setItem(row,2,W.QTableWidgetItem(describe(track)));records.append((source,track))
    add(path,data)
    def add_files():
        names,_=W.QFileDialog.getOpenFileNames(dialog,'Eklenecek ses / görüntü / altyazı dosyaları',str(path.parent),'Medya ve altyazılar (*.mkv *.mp4 *.webm *.mov *.avi *.mka *.mp3 *.wav *.flac *.aac *.m4a *.srt *.ass *.ssa *.vtt *.sup);;Tüm dosyalar (*)')
        if not names:return
        def work(cancel,progress):return [(Path(name),probe(Path(name),cancel)) for name in names]
        page.owner.run_task(work,lambda items:[add(source,info) for source,info in items])
    layout.addWidget(button('Ses / görüntü / altyazı ekle',add_files))
    def apply():
        selected=[(source,track['index']) for row,(source,track) in enumerate(records) if view.item(row,0).checkState()==C.Qt.CheckState.Checked]
        if not selected:W.QMessageBox.information(dialog,'Parça seçimi','En az bir parça işaretleyin.');return
        target=output_target(dialog,path,'mkv','birlesik')
        if target:start(page,dialog,lambda cancel,progress:merge(selected,target,cancel,progress))
    layout.addLayout(ActionGrid([button('Vazgeç',dialog.reject),button('Yeni MKV oluştur',apply,'primary')]))
    dialog.exec()


def clip_dialog(page,path,data):
    from AltyaziMotoru import millis
    dialog,layout=dialog_base(page,'Videodan zaman aralığı çıkar')
    layout.addWidget(label(path.name,'muted',True))
    form=W.QFormLayout();start_time=W.QLineEdit('00:15:00,000');end_time=W.QLineEdit('00:30:00,000')
    for control in (start_time,end_time):control.setPlaceholderText('00:00:00,000')
    form.addRow('Başlangıç',start_time);form.addRow('Bitiş',end_time)
    formats=combo(list(CLIPS));form.addRow('Çıktı biçimi',formats);layout.addLayout(form)
    layout.addWidget(label('Yalnız seçilen zaman aralığı yeni dosyaya yazılır. Kesin başlangıç/bitiş için görüntü yeniden kodlanır. İlk görüntü ve ilk ses izi kullanılır; altyazılar kesite gömülmez. Kaynak korunur.','muted',True));layout.addStretch()
    def apply():
        try:
            begin=millis(start_time.text());end=millis(end_time.text())
            if not 0<=begin<end:raise ValueError('Başlangıç bitişten önce olmalı.')
            duration=float(data.get('format',{}).get('duration',0))*1000
            if end>duration:raise ValueError('Bitiş videonun süresini aşıyor.')
        except Exception as exc:W.QMessageBox.warning(dialog,'Zaman aralığı',str(exc));return
        name=formats.currentText();suffix=CLIPS[name][0];target=output_target(dialog,path,suffix,'kesit')
        if target:start(page,dialog,lambda cancel,progress:clip(path,begin,end,name,target,cancel,progress))
    layout.addLayout(ActionGrid([button('Vazgeç',dialog.reject),button('Kesiti dışa aktar',apply,'primary')]))
    dialog.exec()
