"""Native workspace for searching candidates for already-confirmed missing episodes."""
import copy
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W
from PanelWidgets import W
from ModernArayuz import label,button,table,card,ActionGrid
from EksikBolumKaynaklari import make_jobs,run_search,SourceClient,query_url,link_info,source_url

class MissingSourcePage(W.QWidget):
    def __init__(self,owner,rows,back):
        super().__init__();self.owner=owner;self.back=back;self.jobs,self.omitted=make_jobs(rows);self.client=SourceClient();self.result_rows=[]
        layout=W.QVBoxLayout(self);layout.setContentsMargins(20,20,20,20);layout.setSpacing(14)
        layout.addWidget(label('Eksik bölümler için bağlantı ara','title'))
        layout.addWidget(label('Kaynak: ReleaseBB. Yalnız dizi adı ve bölüm/sezon numarası gönderilir; dosyalarınız ve klasör yollarınız gönderilmez. Sonuçlar dosya adlarına göre karşılaştırılır; dosya içeriği ve bağlantının çalışması doğrulanmaz.','muted',True))
        settings,sl=card();form=W.QGridLayout();self.resolution=W.QComboBox();self.resolution.addItems(['Arşivle aynı','720p','1080p','2160p','Her çözünürlük']);self.codec=W.QComboBox();self.codec.addItems(['Arşivle aynı','HEVC / x265','AVC / x264','AV1','Her kodek']);self.group=W.QComboBox();self.group.addItems(['PSA','Arşivle aynı','Her yayıncı']);self.packs=W.QCheckBox('Sezon paketi adaylarını da ara');self.packs.setChecked(True)
        for col,(title,control) in enumerate([('Çözünürlük',self.resolution),('Kodek',self.codec),('Yayıncı',self.group)]):form.addWidget(label(title,'muted'),0,col);form.addWidget(control,1,col)
        sl.addLayout(form);sl.addWidget(self.packs);layout.addWidget(settings)
        self.filter=W.QLineEdit();self.filter.setPlaceholderText('Dizi veya bölüm süz: ör. SVU veya S02E03');self.filter.textChanged.connect(self.filter_jobs);layout.addWidget(self.filter)
        self.queue=table(['SEÇ','DİZİ','YIL','EKSİK BÖLÜM','ARAMA DURUMU']);self.queue.setMinimumHeight(180);self.queue.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch);self.queue.horizontalHeader().setSectionResizeMode(4,W.QHeaderView.ResizeMode.Stretch);self.queue.setColumnWidth(0,50);self.queue.setColumnWidth(2,70);self.queue.setColumnWidth(3,110);self.queue.setRowCount(len(self.jobs))
        for index,job in enumerate(self.jobs):
            check=W.QTableWidgetItem();check.setFlags(C.Qt.ItemFlag.ItemIsEnabled|C.Qt.ItemFlag.ItemIsUserCheckable);check.setCheckState(C.Qt.CheckState.Unchecked);self.queue.setItem(index,0,check)
            for col,text in enumerate([job['title'],job.get('year',''),self.code(job),'Bekliyor'],1):self.queue.setItem(index,col,W.QTableWidgetItem(text))
        layout.addWidget(self.queue)
        self.status=label(f'{len(self.jobs)} yayımlanmış eksik bölüm listelendi. Bir aramada en fazla 100 bölüm seçin.'+(' Liste sınırı nedeniyle '+str(self.omitted)+' bölüm gösterilmedi.' if self.omitted else '') if self.jobs else 'Eşleşmesi doğrulanmış, eksik bölümü bulunan dizi yok. Önce Arşivi kontrol et ile analiz yapın.','muted',True);layout.addWidget(self.status)
        self.search_button=button('İşaretli eksikleri ara',self.start,'primary',tooltip='İşaretli, yayımlanmış eksik bölümler için ReleaseBB kaynak sayfalarını arar. Medya dosyası indirmez.');self.search_button.setEnabled(bool(self.jobs));layout.addLayout(ActionGrid([self.search_button,button('Görünenleri seç / kaldır',self.toggle),button('Sonuçları temizle',self.clear),button('Arşiv analizine dön',self.back)]))
        layout.addWidget(label('Bulunan bağlantı adayları','section'));self.results=table(['DİZİ / BÖLÜM','EŞLEŞME','SUNUCU / TÜR','DOSYA ADI']);self.results.setMinimumHeight(220);self.results.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch);self.results.horizontalHeader().setSectionResizeMode(3,W.QHeaderView.ResizeMode.Stretch);self.results.setColumnWidth(1,210);self.results.setColumnWidth(2,150);self.results.itemSelectionChanged.connect(self.selection_changed);layout.addWidget(self.results)
        self.open_button=button('Seçili bağlantıyı aç',lambda:self.open_link('url'),tooltip='Bağlantıyı tarayıcıda açar. Magnet bağlantısı seçilirse torrent uygulamanız açılabilir.');self.source_button=button('Kaynak sayfayı aç',lambda:self.open_link('source_url'));self.query_button=button('Arama sayfasını aç',self.open_search);layout.addLayout(ActionGrid([self.open_button,self.source_button,self.query_button]));self.queue.itemSelectionChanged.connect(self.selection_changed);self.selection_changed()
        layout.addWidget(label('Sezon paketleri eksik bölümleri içeriyor kabul edilmez. Farklı yüklemelerin parçalarını karıştırmayın. Aracı sayfa, torrent araması ve doğrudan sunucu adresleri ayrı etiketlenir. İndirme veya reklam/doğrulama geçişi kendiliğinden başlatılmaz.','muted',True))
    @staticmethod
    def code(job):return f"S{job['season']:02}E{job['episode']:02}"
    def filter_jobs(self,text):
        text=text.casefold().strip()
        for i,j in enumerate(self.jobs):self.queue.setRowHidden(i,text not in (j['title']+' '+self.code(j)).casefold())
    def toggle(self):
        indices=[i for i in range(len(self.jobs)) if not self.queue.isRowHidden(i)];state=not all(self.queue.item(i,0).checkState()==C.Qt.CheckState.Checked for i in indices)
        for i in indices:self.queue.item(i,0).setCheckState(C.Qt.CheckState.Checked if state else C.Qt.CheckState.Unchecked)
    def clear(self):self.result_rows=[];self.results.setRowCount(0);self.selection_changed()
    def start(self):
        selected=[]
        for i,job in enumerate(self.jobs):
            if self.queue.item(i,0).checkState()!=C.Qt.CheckState.Checked:continue
            item=copy.deepcopy(job);prefs=item['preferences']
            if self.resolution.currentText()!='Arşivle aynı':prefs['resolution']='' if self.resolution.currentText()=='Her çözünürlük' else self.resolution.currentText()
            if self.codec.currentText()!='Arşivle aynı':prefs['codec']={'HEVC / x265':'h265','AVC / x264':'h264','AV1':'av1','Her kodek':''}[self.codec.currentText()]
            if self.group.currentText()!='Arşivle aynı':prefs['group']='' if self.group.currentText()=='Her yayıncı' else 'PSA'
            selected.append(item)
        if not selected:self.status.setText('Aranacak bölümlerin kutularını işaretleyin.');return
        if len(selected)>100:self.status.setText('Bir aramada en fazla 100 bölüm seçin. Dizi/bölüm süzgeciyle kapsamı daraltabilirsiniz.');return
        include=self.packs.isChecked()
        def work(cancel,progress):return run_search(selected,cancel,progress,client=self.client,include_packs=include)
        def done(result):
            self.clear();completed={item['job']['id']:item for item in result['items']}
            for job in selected:
                item=completed.get(job['id']);state='Durduruldu; aranmadı' if item is None else f"{len(item['results'])} aday" if item['results'] else 'Kaynağa erişilemedi' if item['errors'] else 'Bu kaynakta aday yok'
                self.queue.item(job['id'],4).setText(state)
                if item is None:continue
                if item['errors']:self.queue.item(job['id'],4).setToolTip('\n'.join(item['errors']))
                for row in item['results']:self.add_result(job,row)
                if not item['results']:self.add_result(job,dict(kind='error' if item['errors'] else 'empty',name='; '.join(item['errors']) or 'Dosya adıyla eşleşen bağlantı yok.',host='',url='',source_url='',search_url=item['search_url']))
            self.status.setText(('Arama durduruldu; tamamlanan sonuçlar korundu. ' if result['cancelled'] else 'Arama tamamlandı. ')+f"{len(result['items'])}/{len(selected)} bölüm arandı. Sonuçlar bağlantı adayıdır; hiçbir medya dosyası indirilmedi.")
            self.selection_changed()
        self.owner.run_task(work,done)
    def add_result(self,job,row):
        item=dict(row,job=job,search_url=row.get('search_url') or query_url(job['title'],job['season'],job['episode']));self.result_rows.append(item);i=self.results.rowCount();self.results.insertRow(i)
        kind={'match':'Bölüm / sürüm adı eşleşiyor','alternative':'Alternatif / eksik bilgi','pack':'Sezon paketi adayı','error':'Kaynak hatası','empty':'Bulunamadı'}[row['kind']]
        transport={'intermediary':'Aracı sayfa','torrent':'Magnet','torrent_file':'.torrent dosyası','torrent_search':'Torrent arama sayfası','file':'Dosya sunucusu'}.get(row.get('transport'),'')
        if row.get('part'):transport+=f" · Part {row['part']}"
        details='Farklar: '+', '.join(row.get('differs',[])) if row.get('differs') else 'Dosya içeriği ve bağlantının çalışması doğrulanmadı.'
        if row['kind']=='pack':details+=' Bu paketin eksik bölümü içerdiği veya arşiv parçalarının birbirini tamamladığı doğrulanmadı.'
        for col,text in enumerate([job['title']+' · '+self.code(job),kind,(row.get('host','')+' · '+transport).strip(' ·'),row.get('name','')]):
            cell=W.QTableWidgetItem(text);cell.setToolTip(details+'\n'+row.get('source_url',''));self.results.setItem(i,col,cell)
    def selection_changed(self):
        i=self.results.currentRow();row=self.result_rows[i] if 0<=i<len(self.result_rows) else {}
        self.open_button.setEnabled(bool(row.get('url')));self.source_button.setEnabled(bool(row.get('source_url')));self.query_button.setEnabled(bool(row) or self.queue.currentRow()>=0)
    def open_link(self,field):
        i=self.results.currentRow()
        if not 0<=i<len(self.result_rows):return
        url=self.result_rows[i].get(field,'')
        if field=='url':
            if not link_info(url,'https://search.rlsbb.to/'):return
        else:
            try:source_url(url)
            except ValueError:return
        G.QDesktopServices.openUrl(C.QUrl(url))
    def open_search(self):
        i=self.results.currentRow()
        if 0<=i<len(self.result_rows):url=self.result_rows[i]['search_url']
        elif self.queue.currentRow()>=0:
            job=self.jobs[self.queue.currentRow()];url=query_url(job['title'],job['season'],job['episode'])
        else:return
        G.QDesktopServices.openUrl(C.QUrl(source_url(url)))
