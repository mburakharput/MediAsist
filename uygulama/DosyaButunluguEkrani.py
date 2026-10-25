"""Inline, read-only archive integrity controls."""
from pathlib import Path
from PySide6 import QtWidgets as W
from PanelWidgets import W
from ModernArayuz import label,button,table,ActionGrid
from DosyaButunlugu import scan,read_manifest,write_manifest

class IntegrityPage(W.QWidget):
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.folder=None;self.result=None
        layout=W.QVBoxLayout(self);layout.setContentsMargins(24,24,24,24);layout.setSpacing(16)
        layout.addWidget(label('Dosya bütünlüğü ve kopyalar','title'))
        layout.addWidget(label('Dosyaları yalnız okur; silmez, taşımaz ve adlarını değiştirmez. Adları farklı olsa bile aynı boyut ve SHA-256 parmak izine sahip dosyaları birlikte gösterir. Disk bağlantıları ayrı kopya sayılmaz.','muted',True))
        self.path=label('Önce kontrol edilecek klasörü seçin.','muted',True);layout.addWidget(self.path)
        layout.addLayout(ActionGrid([button('Arşiv klasörü seç',self.choose),button('Aynı içerikli kopyaları bul',lambda:self.start('duplicates'),tooltip='Önce boyutları karşılaştırır; aynı boyuttaki dosyaları okuyup SHA-256 ile gruplar. Hiçbir kopya otomatik silinmez.'),button('Bütünlük kaydı oluştur',lambda:self.start('snapshot'),tooltip='Tüm dosyaları okuyup yeni bir SHA-256 başvuru kaydı oluşturur. Büyük arşivlerde uzun sürebilir.'),button('Eski kayıtla karşılaştır',lambda:self.start('compare'),tooltip='Önceki MediaSist kaydına göre değişen, eksik ve yeni dosyaları gösterir. Klasör taşınmış olabilir; göreli yollar kullanılır.')]))
        layout.addWidget(label('İlk kayıt, dosyaların o andaki durumunu saklar; videonun sağlam oynadığını kanıtlamaz. Sonraki karşılaştırma değişiklikleri gösterir; değişiklik her zaman bozulma anlamına gelmez. Klasör ve dosya bağlantıları izlenmez. ZIP/RAR dosyalarının dış içeriği karşılaştırılır; içleri açılmaz.','muted',True))
        self.status=label('Kontrol çevrimdışı çalışır. İşlem sırasında arşivde değişiklik yapmayın. Durdur düğmesiyle kesebilirsiniz.','muted',True);layout.addWidget(self.status)
        self.grid=table(['DOSYA / GÖRELİ YOL','SONUÇ','BOYUT (BAYT)','SHA-256']);self.grid.setMinimumHeight(320)
        self.grid.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch);self.grid.horizontalHeader().setSectionResizeMode(3,W.QHeaderView.ResizeMode.Stretch);self.grid.setColumnWidth(1,180);self.grid.setColumnWidth(2,140);layout.addWidget(self.grid,1)
        self.save_button=button('Bütünlük kaydını kaydet',self.save);self.save_button.setEnabled(False)
        layout.addLayout(ActionGrid([self.save_button,button('Çalışma alanına dön',owner.return_to_workspace)]))
    def choose(self):
        folder=W.QFileDialog.getExistingDirectory(self,'Arşiv klasörü seç')
        if folder:self.set_folder(folder)
    def set_folder(self,folder):
        self.folder=Path(folder);self.path.setText(str(self.folder));self.result=None;self.grid.setRowCount(0);self.save_button.setEnabled(False)
    def start(self,mode):
        if self.folder is None:self.status.setText('Önce arşiv klasörünü seçin.');return
        baseline=None
        if mode=='compare':
            filename,_=W.QFileDialog.getOpenFileName(self,'Önceki bütünlük kaydını seç','','MediaSist kontrol kaydı (*.json)')
            if not filename:return
            baseline=Path(filename)
        root=self.folder;self.result=None;self.save_button.setEnabled(False);self.grid.setRowCount(0);self.status.setText('Dosyalar okunuyor. Büyük arşivlerde işlem uzun sürebilir…')
        def work(cancel,progress):
            try:
                data=read_manifest(baseline) if baseline else None
                return scan(root,mode,cancel,progress,baseline=data,exclude=[baseline] if baseline else [])
            except (OSError,ValueError) as exc:return dict(failure=str(exc))
        def done(result):
            if 'failure' in result:self.status.setText('Kontrol başlatılamadı: '+result['failure']);return
            self.show_result(result,mode)
        self.owner.run_task(work,done)
    def show_result(self,result,mode):
        self.result=result;rows=result['rows'];self.grid.setRowCount(min(len(rows),10000))
        for i,r in enumerate(rows[:10000]):
            for j,text in enumerate([r['path'],r['status'],str(r['size']),r['sha256']]):
                cell=W.QTableWidgetItem(text);cell.setToolTip(text);self.grid.setItem(i,j,cell)
        self.save_button.setEnabled(mode=='snapshot' and result['complete'] and not result['cancelled'])
        prefix='Durduruldu; sonuçlar eksik olabilir. ' if result['cancelled'] else 'Kontrol tamamlandı. '
        if mode=='duplicates':detail=f"{result.get('groups',0)} aynı içerik grubu, {len(rows)} dosya. Dosyalar silinmedi."
        elif mode=='compare':
            from collections import Counter
            counts=Counter(r['status'] for r in rows);detail=' · '.join(f'{k}: {v}' for k,v in sorted(counts.items())) or 'Karşılaştırılacak dosya yok.'
        else:detail=f"{result['hashed']} dosyanın parmak izi hazır. Kaydet düğmesiyle başvuru kaydı oluşturabilirsiniz." if result['complete'] else 'Tamamlanmamış kontrol kaydedilemez.'
        errors=result['errors'];message=prefix+f"{result['files']} dosya bulundu. "+detail
        if errors:message+=f' {len(errors)} okuma hatası var. Ayrıntılar bu yazının üzerinde bekleyince görünür.'
        if len(rows)>10000:message+=' İlk 10.000 sonuç gösteriliyor; daha küçük bir klasör seçebilirsiniz.'
        self.status.setText(message);self.status.setToolTip('\n'.join(errors[:100]))
    def save(self):
        if self.result is None:return
        filename,_=W.QFileDialog.getSaveFileName(self,'Yeni bütünlük kaydını kaydet','MediaSist-butunluk.json','MediaSist kontrol kaydı (*.json)')
        if not filename:return
        try:write_manifest(filename,self.result)
        except Exception as exc:self.status.setText('Kayıt yazılamadı: '+str(exc)+' Önceki kaydı korumak için yeni bir dosya adı seçin.');return
        self.status.setText('Bütünlük kaydı kaydedildi. Gelecekte aynı arşiv klasörünü seçip Eski kayıtla karşılaştır düğmesini kullanın. Kaydı arşiv klasörünün dışında saklayın.')
