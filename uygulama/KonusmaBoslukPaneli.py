"""Studio speech-gap review: read-only results, shared application task/cancel."""
from pathlib import Path
from PySide6 import QtCore as C, QtWidgets as W
from AltyaziKarsilastirmaPaneli import _time


class KonusmaBoslukPaneli(W.QWidget):
    """Only performs read-only analysis. Never edits subtitles or writes results."""

    def __init__(self, workspace, parent=None):
        super().__init__(parent)
        self.workspace = workspace
        self.active_page = None
        self.video = None
        self.result = None
        self.result_srt = None
        self.result_video = None
        self.running = False
        self.decisions = {}  # only this analysis session; no writes to SRT
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)
        row = W.QHBoxLayout()
        self.video_label = W.QLabel('Video seçilmedi')
        self.video_label.setWordWrap(True)
        row.addWidget(self.video_label, 1)
        self.choose_button = W.QPushButton('Video seç')
        self.choose_button.clicked.connect(self.choose_video)
        row.addWidget(self.choose_button)
        self.start_button = W.QPushButton('Konuşma boşluklarını incele')
        self.start_button.clicked.connect(self.start)
        row.addWidget(self.start_button)
        self.close_button = W.QPushButton('Paneli kapat')
        self.close_button.clicked.connect(self.hide)
        row.addWidget(self.close_button)
        layout.addLayout(row)
        self.status = W.QLabel('Yalnız inceleme önerisi üretir. Müzik ve senkron kayması yanlış aday oluşturabilir.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.table = W.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(['Başlangıç', 'Bitiş', 'Ses etkinliği', 'Güven', 'İnceleme durumu'])
        self.table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAccessibleName('Altyazısız konuşma inceleme adayları')
        self.table.currentCellChanged.connect(self.show_row)
        layout.addWidget(self.table, 1)
        decisions = W.QHBoxLayout()
        self.reviewed_button = W.QPushButton('İncelendi')
        self.reviewed_button.clicked.connect(lambda: self.mark_selected('incelendi'))
        decisions.addWidget(self.reviewed_button)
        self.ignore_button = W.QPushButton('Yok say')
        self.ignore_button.clicked.connect(lambda: self.mark_selected('yok_sayildi'))
        decisions.addWidget(self.ignore_button)
        self.reset_button = W.QPushButton('Kararı temizle')
        self.reset_button.clicked.connect(lambda: self.mark_selected('bekliyor'))
        decisions.addWidget(self.reset_button)
        decisions.addStretch(1)
        layout.addLayout(decisions)
        self.details = W.QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(75)
        layout.addWidget(self.details)

    def set_page(self, page):
        if self.running:
            return
        self.active_page = page
        self.result = None
        self.decisions.clear()
        self.result_srt = None
        self.result_video = None
        self.table.setRowCount(0)
        self.details.clear()
        self.video = str(page.video_panel.path) if page.video_panel is not None and page.video_panel.path else None
        self.video_label.setText(Path(self.video).name if self.video else 'Video seçilmedi')
        self.status.setText('Yalnızca diskteki kayıtlı SRT incelenir; kaydedilmemiş düzenlemeler analize alınmaz.')
        self.start_button.setEnabled(bool(page.path and self.video))

    def choose_video(self):
        if self.running or self.active_page is None:
            return
        folder = str(Path(self.active_page.path).parent) if self.active_page.path else ''
        path, _ = W.QFileDialog.getOpenFileName(self, 'Konuşma analizi için video seç', folder,
                                                  'Video (*.mkv *.mp4 *.avi *.mov *.webm *.m4v);;Tüm dosyalar (*)')
        if path:
            self.video = path
            self.video_label.setText(Path(path).name)
            self.start_button.setEnabled(bool(self.active_page.path))
            self.result = None
            self.decisions.clear()
            self.result_srt = None
            self.result_video = None
            self.table.setRowCount(0)
            self.details.clear()

    def start(self):
        if self.running or self.active_page is None or not self.video:
            return False
        page = self.active_page
        if not page.path or Path(page.path).suffix.lower() != '.srt':
            self.status.setText('Konuşma boşluğu analizi için kayıtlı bir SRT seçin.')
            return False
        # Avoid presenting a report that ignores unsaved editor changes.
        if page.is_dirty():
            self.status.setText('Önce altyazı düzenlemelerini kaydedin veya geri alın. Kaydedilmemiş metin analiz edilmez.')
            return False
        srt, video = str(page.path), str(self.video)
        self.result = None
        self.decisions.clear()
        self.result_srt = None
        self.result_video = None
        self.table.setRowCount(0)
        self.details.clear()
        def task(cancel, progress):
            from KonusmaBoslukAnalizi import video_ile_incele
            return video_ile_incele(video, srt, cancel=cancel, progress=progress)
        def done(result):
            self.running = False
            self.start_button.setEnabled(bool(self.active_page and self.active_page.path and self.video))
            if result is None:
                self.status.setText('İşlem durduruldu; inceleme sonucu bulunmuyor.')
                return
            # Refuse stale results if the user switched files while task was running.
            if not self.active_page or str(self.active_page.path) != srt or self.video != video:
                self.status.setText('Kaynak seçimi değişti; eski analiz sonucu gösterilmedi.')
                return
            self.populate(result)
            self.result_srt = srt
            self.result_video = video
            summary = getattr(self.workspace, "review_summary_panel", None)
            if summary is not None and summary.isVisible():
                summary.refresh()
        started = self.workspace.owner.run_task(task, done)
        if started:
            self.running = True
            self.start_button.setEnabled(False)
            self.status.setText('Ses taranıyor… Durdurmak için uygulamanın Durdur düğmesini kullanın.')
        return bool(started)

    def populate(self, result):
        self.decisions.clear()
        self.result = result
        candidates = result.get('adaylar', [])
        self.table.setRowCount(len(candidates))
        for row, value in enumerate(candidates):
            fields = (_time(value['baslangic_ms']), _time(value['bitis_ms']),
                      f"{value['konusma_orani']:.0%}",
                      'Orta' if value.get('guven') == 'orta' else 'Düşük', 'Bekliyor')
            for col, field in enumerate(fields):
                self.table.setItem(row, col, W.QTableWidgetItem(field))
        self.status.setText(f"{len(candidates)} altyazısız konuşma adayı · {result.get('ses_kanali', '')}. "
                            'Bunlar çeviri hatası kanıtı değildir; zamanlama ve müziği kontrol edin.')
        if candidates:
            self.table.setCurrentCell(0, 0)
        else:
            self.details.setPlainText('İnceleme eşiğini geçen altyazısız konuşma aralığı bulunamadı.')

    def show_row(self, row, column, old_row, old_column):
        candidates = self.result.get('adaylar', []) if self.result else []
        if not 0 <= row < len(candidates):
            self.details.clear()
            return
        candidate = candidates[row]
        riskler = candidate.get('riskler') or ()
        self.details.setPlainText(f"{_time(candidate['baslangic_ms'])} – {_time(candidate['bitis_ms'])}\n"
                                  + candidate.get('aciklama', 'İnceleme adayı')
                                  + ('\n' + ' '.join(riskler) if riskler else '')
                                  + '\nMüzik / arka plan konuşması otomatik olarak kesin ayırt edilemez.')

    def mark_selected(self, decision):
        if decision not in ('incelendi', 'yok_sayildi', 'bekliyor'):
            raise ValueError('Geçersiz inceleme kararı')
        index = self.table.currentRow()
        if not self.result or not 0 <= index < len(self.result.get('adaylar', [])):
            return False
        if decision == 'bekliyor':
            self.decisions.pop(index, None)
        else:
            self.decisions[index] = decision
        self.table.item(index, 4).setText({'incelendi':'İncelendi',
                                            'yok_sayildi':'Yok sayıldı',
                                            'bekliyor':'Bekliyor'}[decision])
        summary = getattr(self.workspace, 'review_summary_panel', None)
        if summary is not None and summary.isVisible():
            summary.refresh()
        return True
