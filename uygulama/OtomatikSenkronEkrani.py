"""Batch auto-sync workspace. Analysis and publication are separate user actions."""
from pathlib import Path
from PySide6 import QtCore as C, QtWidgets as W
from PanelWidgets import W
from ModernArayuz import label, button, card, table, ActionGrid


class AutoSyncPage(W.QWidget):
    def __init__(self, owner):
        super().__init__();self.owner=owner;self.result=None
        layout=W.QVBoxLayout(self);layout.setContentsMargins(0,16,0,0);layout.setSpacing(16)
        layout.addWidget(label('Toplu otomatik senkron','title'))
        layout.addWidget(label('Arşivinizdeki SRT altyazıları video sesiyle karşılaştırın. Uygun düzeltmeleri topluca yeni dosya olarak kaydedin.','muted',True))
        f,fl=card('preview');layout.addWidget(f)
        fl.addWidget(label('Kontrollü otomatik işlem','section'))
        fl.addWidget(label('Ses–metin zaman uyumu bir doğruluk yüzdesi değildir. Farklı kurgu, az konuşma, müzik veya belirsiz eşleşmeler incelemeye ayrılır. Video ve kaynak altyazı değiştirilmez.','muted',True))
        f,fl=card();layout.addWidget(f,1)
        bar=W.QHBoxLayout();bar.addWidget(label('Arşiv klasörü','section'));bar.addStretch();bar.addWidget(button('Klasör seç ve analiz et',self.choose,'primary',tooltip='Alt klasörlerdeki videoları ve altyazıları eşleştirir. SRT zamanlarını konuşma sesiyle karşılaştırır; kaynaklarda değişiklik yapmaz.'));fl.addLayout(bar)
        self.folder=label('Henüz klasör seçilmedi.','muted',True);fl.addWidget(self.folder)
        self.grid=table(['SEÇ','ALTYAZI','VİDEO','DURUM','KAYMA / ÖLÇEK','AÇIKLAMA'])
        self.grid.setMinimumHeight(190);self.grid.setColumnWidth(0,45);self.grid.setColumnWidth(3,155);self.grid.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch);self.grid.horizontalHeader().setSectionResizeMode(5,W.QHeaderView.ResizeMode.Stretch);fl.addWidget(self.grid,1)
        self.status=label('Yerel FFmpeg, FFprobe ve konuşma algılama kullanılır. Dosyalar internete gönderilmez.','muted',True);fl.addWidget(self.status)
        select_button=button('Uygunları seç / kaldır',self.toggle,tooltip='Yalnız denetimleri geçen düzeltmeler seçilebilir. İnceleme gerektiren sonuçlar toplu kayda dahil edilmez.');self.save_button=button('Onayla ve uygula',self.save,'primary',tooltip='Seçili ve kayda uygun sonuçları .MediAsist.senkron.vN.srt adıyla kaydeder. Kaynakları veya mevcut çıktıları değiştirmez.');fl.addLayout(ActionGrid([select_button,self.save_button]))
        self.grid.cellDoubleClicked.connect(self.details)
        self.save_button.setEnabled(False)
        layout.addWidget(label('İlk sürüm: ayrı SRT dosyaları. ASS/SSA, görüntü altyazıları ve MKV içine gömülü altyazılar otomatik değiştirilmez. Tarama sürerken üstteki Durdur düğmesini kullanabilirsiniz.','muted',True))

    def choose(self):
        initial=self.result['folder'] if self.result else self.owner.preferences.get('archive_root','')
        folder=W.QFileDialog.getExistingDirectory(self,'Senkron denetlenecek arşiv klasörü',initial)
        if not folder:return
        self.start(folder)

    def start(self,folder):
        from OtomatikSenkron import analyze
        from Yollar import RAPOR_KLASORU
        def done(result):
            self.result=result;self.refresh()
        return self.owner.run_task(lambda cancel,progress:analyze(folder,RAPOR_KLASORU/'Senkron',cancel,progress),done)

    def refresh(self):
        rows=self.result['rows'];self.folder.setText(self.result['folder']);self.grid.setRowCount(len(rows))
        for index,row in enumerate(rows):
            check=W.QTableWidgetItem();flags=C.Qt.ItemFlag.ItemIsEnabled
            if row['state']=='Kayda uygun':flags|=C.Qt.ItemFlag.ItemIsUserCheckable
            check.setFlags(flags);check.setCheckState(C.Qt.CheckState.Checked if row['state']=='Kayda uygun' else C.Qt.CheckState.Unchecked);self.grid.setItem(index,0,check)
            shift=f"{row['offset']:+.2f} sn · ×{row['scale']:.5f}" if 'offset' in row else '—'
            for column,value in enumerate([Path(row['source']).name,Path(row['video']).name if row['video'] else '—',row['state'],shift,row['reason']],1):
                item=W.QTableWidgetItem(value);item.setToolTip(str(row['source']) if column==1 else str(row['video']) if column==2 else value);self.grid.setItem(index,column,item)
        ready=sum(r['state']=='Kayda uygun' for r in rows);review=sum(r['state'] in ('İnceleme gerekli','Eşleşme gerekli') for r in rows)
        self.save_button.setEnabled(bool(ready))
        self.status.setText(('Tarama durduruldu; sonuçlar kısmi. ' if self.result['cancelled'] else '')+f'{len(rows)} altyazı · {ready} kayda uygun · {review} inceleme gerekli. Rapor: '+self.result['report'])

    def toggle(self):
        if not self.result:return
        indexes=[i for i,r in enumerate(self.result['rows']) if r['state']=='Kayda uygun']
        state=C.Qt.CheckState.Checked if any(self.grid.item(i,0).checkState()!=C.Qt.CheckState.Checked for i in indexes) else C.Qt.CheckState.Unchecked
        for i in indexes:self.grid.item(i,0).setCheckState(state)

    def details(self,index,column):
        if not self.result:return
        row=self.result['rows'][index];text=row['reason']+'\n\nVideo: '+row['video']+'\nAltyazı: '+row['source']
        if 'score' in row:text+=f"\n\nZaman uyum katsayısı: {row['before']:.3f} → {row['score']:.3f} (doğruluk yüzdesi değildir)"
        text+='\n\n'+'\n'.join(f"Bölge {i+1}: kalan kayma {w['residual']:+.2f} sn · uyum {w['score']:.3f}" for i,w in enumerate(row.get('windows',[])))
        if row.get('output'):text+='\nÇıktı: '+row['output']
        W.QMessageBox.information(self,'Senkron değerlendirmesi',text)

    def save(self):
        if not self.result:return
        selected=[r for i,r in enumerate(self.result['rows']) if r['state']=='Kayda uygun' and self.grid.item(i,0).checkState()==C.Qt.CheckState.Checked]
        if not selected:return
        if not self.owner.confirm('Yeni senkron altyazıları kaydet',f'{len(selected)} altyazı ayrı SRT dosyası olarak kaydedilecek. Kaynaklar korunur. Bu değerlendirme kusursuz senkron garantisi değildir. Devam edilsin mi?'):return
        from OtomatikSenkron import publish
        def done(results):
            self.refresh();errors=[r['error'] for r in results if not r['ok']]
            if errors:W.QMessageBox.warning(self,'Kaydedilemeyen sonuçlar','\n'.join(errors))
        return self.owner.run_task(lambda cancel,progress:publish(selected,cancel,progress,Path(self.result['report']).with_name('kayit.json')),done)
