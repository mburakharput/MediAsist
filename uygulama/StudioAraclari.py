"""Explicit Qt controls for reversible, previewed subtitle transforms."""
from PySide6 import QtWidgets as W,QtCore as C
from PanelWidgets import W
from ModernArayuz import label,button,combo,table,ActionGrid
from AltyaziMotoru import millis,stamp,issues
from AltyaziAraclari import two_points,fps_convert,line_wrap,replace_text,insert_text,differences,validate_cues

def wire_studio(page):
    page.advanced_buttons={};controls=[]
    commands=[('İki noktadan senkronla',lambda:sync_dialog(page)),('FPS dönüştür',lambda:fps_dialog(page)),('Satırları düzenle',lambda:wrap_dialog(page)),('Bul / değiştir',lambda:replace_dialog(page)),('Zamanlanmış metin ekle',lambda:insert_dialog(page))]
    from AltyaziCakisma import open_preview as overlap_preview
    commands.append(('Çakışmaları düzelt',lambda:overlap_preview(page)))
    for i,(text,fn) in enumerate(commands):
        control=button(text,fn);controls.append(control);page.advanced_buttons[text]=control
    page.advanced_toolbar=ActionGrid(controls)
    from StudioYerlesimi import disclosure
    tools=getattr(page,'secondary_tools',None)
    if tools is not None:tools.addLayout(page.advanced_toolbar)
    else:tools=page.advanced_toolbar
    page.transform_toggle,page.transform_body=disclosure('Zamanlama ve toplu düzenleme',tools,page.editor_layout)
    from ReferansYerlesim import finish_tools
    finish_tools(page)

def ready(page):
    if not page.cues:
        page.owner.statusBar().showMessage('Önce bir SRT dosyası açın.',6000);return False
    return page.commit()

def dialog_base(page,title):
    dialog=W.QDialog(page);dialog.setWindowTitle(title);dialog.setMinimumWidth(620)
    layout=W.QVBoxLayout(dialog);layout.setContentsMargins(26,26,26,26);layout.setSpacing(16);layout.addWidget(label(title,'section'))
    return dialog,layout

def scope_control(page,layout):
    scope=combo(['Tüm satırlar','Seçili satırlar']);layout.addWidget(label('Uygulanacak satırlar','muted'));layout.addWidget(scope)
    def indices():
        if scope.currentIndex()==0:return None
        selected={i.row() for i in page.lines.selectionModel().selectedRows()}
        if not selected:raise ValueError('Tablodan en az bir satır seçin.')
        return selected
    return indices

def preview(page,title,after,notice=None):
    validate_cues(after);changes=differences(page.cues,after)
    if not changes:
        page.owner.statusBar().showMessage('Bu ayarlar bir değişiklik oluşturmuyor.',6000);return False
    dialog,layout=dialog_base(page,title+' · Değişiklik önizlemesi');dialog.resize(1100,650)
    layout.addWidget(label(f'{len(changes)} değişen/eklenen satır · Henüz dosyaya kayıt yapılmadı.','muted'))
    if notice:layout.addWidget(label(notice,'muted',True))
    grid=table(['SATIR','ÖNCE','SONRA','UYARILAR']);grid.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch);grid.horizontalHeader().setSectionResizeMode(2,W.QHeaderView.ResizeMode.Stretch);grid.setColumnWidth(0,85);grid.setColumnWidth(3,170);grid.setRowCount(len(changes));grid.setWordWrap(True);warnings=issues(after)
    def describe(cue):return '—' if cue is None else stamp(cue['start'])+' → '+stamp(cue['end'])+'\n'+cue['text']
    for i,(old,new,before,result) in enumerate(changes):
        for col,text in enumerate([f'{old+1 if old is not None else "+"} → {new+1 if new is not None else "−"}',describe(before),describe(result),' · '.join(warnings.get(new,[]))]):
            item=W.QTableWidgetItem(text);item.setToolTip(text);grid.setItem(i,col,item)
    grid.resizeRowsToContents();layout.addWidget(grid,1)
    layout.addWidget(label('Onayladığınızda açık SRT kaydedilir. Geri al / Yinele kullanılabilir. Dosya dışarıdan değişmişse üzerine yazılmaz.','muted',True))
    actions=W.QHBoxLayout();actions.addStretch();actions.addWidget(button('Vazgeç',dialog.reject));actions.addWidget(button('Önizlemeyi uygula',dialog.accept,'primary'));layout.addLayout(actions)
    if dialog.exec()!=W.QDialog.DialogCode.Accepted:return False
    page.snapshot();page.cues=after;page.render();saved=page.autosave();page.owner.statusBar().showMessage(title+f': {len(changes)} satır '+('kaynak SRT’ye kaydedildi.' if saved else 'bellekte kaldı; kayıt kontrol edilmeli.'),8000);return True

def preview_action(page,dialog,title,calculate):
    try:
        after=calculate()
        if preview(page,title,after):dialog.accept()
    except Exception as exc:W.QMessageBox.warning(dialog,'Değişiklik uygulanmadı',str(exc))

def sync_dialog(page):
    if not ready(page):return
    dialog,layout=dialog_base(page,'İki noktadan senkronizasyon')
    layout.addWidget(label('Altyazıdaki iki zamanı, videoda olması gereken zamanlarla eşleştirin. Aradaki tüm zamanlar oransal olarak düzeltilir; negatif zaman üreten ayarlar uygulanmaz.','muted',True))
    form=W.QFormLayout();controls=[]
    first=min(c['start'] for c in page.cues);last=max(c['end'] for c in page.cues)
    for title,value in [('İlk altyazı zamanı',first),('İlk doğru video zamanı',first),('Son altyazı zamanı',last),('Son doğru video zamanı',last)]:
        control=W.QLineEdit(stamp(value));controls.append(control);form.addRow(title,control)
    layout.addLayout(form);layout.addWidget(button('Değişiklikleri önizle',lambda:preview_action(page,dialog,'İki noktadan senkronizasyon',lambda:two_points(page.cues,*[millis(c.text()) for c in controls])),'primary'));dialog.exec()

def fps_dialog(page):
    if not ready(page):return
    dialog,layout=dialog_base(page,'FPS dönüşümü')
    layout.addWidget(label('Süreler kaynak FPS / hedef FPS oranıyla değiştirilir. Örnek: 24 → 25 dönüşümünde altyazı süreleri kısalır. Video dosyası değiştirilmez.','muted',True))
    values=['24000/1001','24','25','30000/1001','30','50','60'];source=combo(values);target=combo(values);source.setEditable(True);target.setEditable(True);source.setCurrentText('24');target.setCurrentText('25')
    layout.addWidget(label('Kaynak FPS','muted'));layout.addWidget(source);layout.addWidget(label('Hedef FPS','muted'));layout.addWidget(target)
    layout.addWidget(button('Değişiklikleri önizle',lambda:preview_action(page,dialog,'FPS dönüşümü',lambda:fps_convert(page.cues,source.currentText(),target.currentText())),'primary'));dialog.exec()

def wrap_dialog(page):
    if not ready(page):return
    dialog,layout=dialog_base(page,'Okunabilir satır düzeni')
    layout.addWidget(label('Sözcükler bölünmez. Konuşmacı işaretleri korunur. Biçim etiketli ve şarkı satırları değiştirilmez. Metin uzunsa ikiden fazla satır kalabilir; önizlemedeki uyarıları kontrol edin.','muted',True))
    width=W.QSpinBox();width.setRange(15,100);width.setValue(42);width.setSuffix(' karakter');width.setButtonSymbols(W.QAbstractSpinBox.ButtonSymbols.NoButtons);layout.addWidget(width);indices=scope_control(page,layout)
    layout.addWidget(button('Değişiklikleri önizle',lambda:preview_action(page,dialog,'Satır düzenleme',lambda:line_wrap(page.cues,width.value(),indices())),'primary'));dialog.exec()

def replace_dialog(page):
    if not ready(page):return
    dialog,layout=dialog_base(page,'Bul / değiştir');search=W.QLineEdit();replace=W.QLineEdit();case=W.QCheckBox('Büyük/küçük harfe duyarlı');whole=W.QCheckBox('Yalnız tam sözcük')
    layout.addWidget(label('Bul','muted'));layout.addWidget(search);layout.addWidget(label('Şununla değiştir','muted'));layout.addWidget(replace);layout.addWidget(case);layout.addWidget(whole);indices=scope_control(page,layout)
    layout.addWidget(label('Biçim etiketleri korunur. Düzenli ifade çalıştırılmaz; aradığınız metin olduğu gibi eşleştirilir.','muted',True))
    layout.addWidget(button('Değişiklikleri önizle',lambda:preview_action(page,dialog,'Bul / değiştir',lambda:replace_text(page.cues,search.text(),replace.text(),case.isChecked(),whole.isChecked(),indices())),'primary'));dialog.exec()

def insert_dialog(page):
    if not ready(page):return
    last=max(c['end'] for c in page.cues)
    dialog,layout=dialog_base(page,'Boş zaman aralığına metin ekle');form=W.QFormLayout();start=W.QLineEdit(stamp(last+1000));end=W.QLineEdit(stamp(last+4000));gap=W.QSpinBox();gap.setRange(0,10000);gap.setSuffix(' ms');gap.setButtonSymbols(W.QAbstractSpinBox.ButtonSymbols.NoButtons);form.addRow('Başlangıç',start);form.addRow('Bitiş',end);form.addRow('Diğer satırlardan en az boşluk',gap);layout.addLayout(form)
    text=W.QTextEdit();text.setPlaceholderText('Eklemek istediğiniz metni yazın.');layout.addWidget(text)
    layout.addWidget(label('Metin yalnız sizin isteğinizle eklenir. Mevcut altyazıyla çakışan zaman aralığına ekleme yapılamaz; reklam veya imza otomatik eklenmez.','muted',True))
    layout.addWidget(button('Değişiklikleri önizle',lambda:preview_action(page,dialog,'Zamanlanmış metin',lambda:insert_text(page.cues,millis(start.text()),millis(end.text()),text.toPlainText(),gap.value())),'primary'));dialog.exec()
