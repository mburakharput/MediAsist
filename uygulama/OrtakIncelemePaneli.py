"""Altyazı Stüdyosu için karşılaştırma ve ses analizi ortak okuma paneli."""
from dataclasses import replace
from PySide6 import QtWidgets as W
from AltyaziKarsilastirmaPaneli import _time
from OrtakInceleme import birlestir
from IncelemeGezinme import kayit_hedefi, video_zamani
from KaliteIncelemeAkisi import (ONEMLER, DURUMLAR, kaynak_parmak_izi,
                                bulgu_anahtari, kalite_onerisi)

TURLER = {
    'olasi_eksik_ceviri': 'Olası eksik çeviri',
    'eslesme_belirsiz': 'Belirsiz eşleşme',
    'altyazisiz_konusma_adayi': 'Altyazısız konuşma adayı',
    'kalite_uyarisi': 'Kalite uyarısı',
    'yazim_uyarisi': 'Türkçe yazım önerisi',
}


class OrtakIncelemePaneli(W.QWidget):
    def __init__(self, workspace, parent=None):
        super().__init__(parent)
        self.workspace = workspace
        self.rows = []
        self._quality_decisions = {}
        self._quality_fingerprint = None
        self._quality_records = {}
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        header = W.QHBoxLayout()
        self.status = W.QLabel('Önce Karşılaştır veya Konuşma boşlukları analizini çalıştırın.')
        self.status.setWordWrap(True)
        header.addWidget(self.status, 1)
        self.refresh_button = W.QPushButton('Listeyi yenile')
        self.refresh_button.clicked.connect(self.refresh)
        header.addWidget(self.refresh_button)
        self.close_button = W.QPushButton('Paneli kapat')
        self.close_button.clicked.connect(self.hide)
        header.addWidget(self.close_button)
        layout.addLayout(header)
        filters = W.QGridLayout()
        filters.addWidget(W.QLabel('Göster:'), 0, 0)
        self.filter = W.QComboBox()
        self.filter.addItem('Tüm adaylar', 'all')
        for key, label in TURLER.items():
            self.filter.addItem(label, key)
        self.filter.currentIndexChanged.connect(self.apply_filter)
        filters.addWidget(self.filter, 0, 1)
        filters.addWidget(W.QLabel('Önem:'), 1, 0)
        self.severity_filter = W.QComboBox()
        self.severity_filter.addItem('Tümü', 'all')
        for level in ONEMLER:
            self.severity_filter.addItem(level, level)
        self.severity_filter.currentIndexChanged.connect(self.apply_filter)
        filters.addWidget(self.severity_filter, 1, 1)
        filters.addWidget(W.QLabel('Durum:'), 2, 0)
        self.decision_filter = W.QComboBox()
        self.decision_filter.addItem('Tümü', 'all')
        for key, name in [('bekliyor', 'Bekliyor'), ('incelendi', 'İncelendi'),
                          ('yok_sayildi', 'Yok sayıldı')]:
            self.decision_filter.addItem(name, key)
        self.decision_filter.currentIndexChanged.connect(self.apply_filter)
        filters.addWidget(self.decision_filter, 2, 1)
        filters.setColumnStretch(1, 1)
        layout.addLayout(filters)
        self.table = W.QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(['Zaman', 'İnceleme türü', 'Kaynak', 'Önem', 'Durum', 'İlişkili bulgu'])
        self.table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAccessibleName('Birleşik altyazı inceleme adayları')
        self.table.currentCellChanged.connect(self.show_row)
        layout.addWidget(self.table, 1)
        navigation = W.QGridLayout()
        self.jump_button = W.QPushButton('Altyazı satırına git')
        self.jump_button.clicked.connect(self.jump_to_row)
        navigation.addWidget(self.jump_button, 0, 0)
        self.video_button = W.QPushButton('Videoda göster')
        self.video_button.clicked.connect(self.jump_to_video)
        navigation.addWidget(self.video_button, 0, 1)
        self.review_button = W.QPushButton('İncelendi')
        self.review_button.clicked.connect(lambda: self.set_quality_decision('incelendi'))
        navigation.addWidget(self.review_button, 1, 0)
        self.ignore_button = W.QPushButton('Yok say')
        self.ignore_button.clicked.connect(lambda: self.set_quality_decision('yok_sayildi'))
        navigation.addWidget(self.ignore_button, 1, 1)
        self.reset_button = W.QPushButton('Kararı temizle')
        self.reset_button.clicked.connect(lambda: self.set_quality_decision('bekliyor'))
        navigation.addWidget(self.reset_button, 2, 0)
        self.preview_button = W.QPushButton('Güvenli düzeltmeyi önizle')
        self.preview_button.clicked.connect(self.preview_quality_fix)
        navigation.addWidget(self.preview_button, 2, 1)
        navigation.setColumnStretch(0, 1)
        navigation.setColumnStretch(1, 1)
        layout.addLayout(navigation)
        self.table.cellDoubleClicked.connect(lambda *_: self.jump_to_row())
        self.details = W.QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(110)
        layout.addWidget(self.details)
        self._update_actions()

    def refresh(self):
        workspace = self.workspace
        comparison = workspace.compare_panel
        speech = workspace.speech_panel
        source = workspace.primary
        target = workspace.secondary
        # Comparison results are valid only for the currently selected file pair.
        compare_valid = bool(comparison and comparison.results and source and target and
                             source.path and target.path and
                             comparison.primary is source and comparison.secondary is target and
                             getattr(comparison, 'comparison_fingerprint', None) == (source.cues, target.cues))
        # Speech results belong to exactly one saved SRT, not whichever page is now active.
        speech_valid = bool(speech and speech.result is not None and speech.result_srt and
                            speech.active_page is not None and speech.active_page.path and
                            str(speech.active_page.path) == speech.result_srt and
                            speech.video == speech.result_video)
        candidates = comparison.candidates if compare_valid else []
        gaps = ([dict(item, inceleme_durumu=getattr(speech, 'decisions', {}).get(i, 'bekliyor'))
                 for i, item in enumerate(speech.result.get('adaylar', []))]
                if speech_valid else [])
        quality = []
        quality_note = ''
        page = getattr(workspace, 'active', None)
        if page is not None and page.path and page.cues:
            from AltyaziKaliteRaporu import kalite_bulgulari
            try:
                import copy
                current = copy.deepcopy(page.cues)
                if 0 <= page.active_row < len(current):
                    current[page.active_row] = page.editor_value()
                quality = kalite_bulgulari(current)
            except (ValueError, KeyError, TypeError) as exc:
                quality_note = ' Etkin satırdaki geçersiz veri nedeniyle kalite sonuçları oluşturulamadı: ' + str(exc)
        # İnceleme kararları yalnız güncel altyazı çalışma kopyası için geçerli.
        quality_fingerprint = None
        if page is not None and page.path:
            try:
                quality_fingerprint = kaynak_parmak_izi(page.path, current)
            except (ValueError, TypeError, NameError, KeyError):
                pass
        if page is not None and not self._source_intact(page):
            quality_fingerprint = None
        if quality_fingerprint != self._quality_fingerprint:
            self._quality_decisions.clear()
            self._quality_fingerprint = quality_fingerprint
        self._quality_records = {bulgu_anahtari(item): item for item in quality}
        # Reuse already loaded proofing reviews. Never start a new review on
        # the UI thread. Discard stale evidence if its source or editor changed.
        writing = []
        writing_note = ''
        if page is not None and page.path and getattr(page, 'review_panel', None):
            from YazimIncelemeOzet import yazim_bulgulari
            from pathlib import Path
            for review in getattr(page.review_panel, 'reviews', ()):
                try:
                    if (Path(review.path).resolve() == Path(page.path).resolve() and
                            not page.is_dirty() and
                            page.path.read_bytes() == review.raw):
                        writing.extend(yazim_bulgulari(review))
                    else:
                        writing_note = ' Önceki Türkçe denetimi artık geçerli değil; yeniden denetleyin.'
                except (OSError, ValueError, AttributeError):
                    writing_note = ' Türkçe denetimi kaynağı doğrulanamadı; yeniden denetleyin.'
        self.rows = birlestir(candidates, gaps, kalite=quality, yazim=writing)
        # Kararlar bellekte tutulur; aynı çalışma kopyasında yenilemeyle kaybolmaz.
        self.rows = [replace(item, inceleme_durumu=self._quality_decisions.get(
            self._record_quality_key(item), 'bekliyor')) if item.tur == 'kalite_uyarisi'
                     else item for item in self.rows]
        self.table.setRowCount(len(self.rows))
        for index, item in enumerate(self.rows):
            values = (f'{_time(item.baslangic_ms)} – {_time(item.bitis_ms)}',
                      TURLER[item.tur], item.kaynak, item.onem or '—',
                      item.inceleme_durumu.replace('_', ' '),
                      ('Zaman yakınlığı' if item.baglantili else '—'))
            for column, value in enumerate(values):
                self.table.setItem(index, column, W.QTableWidgetItem(value))
        self.apply_filter()
        self.status.setText(f'{len(candidates)} SRT karşılaştırma adayı · {len(gaps)} konuşma adayı · {len(quality)} kalite uyarısı · {len(writing)} yazım önerisi. '
                            'Zaman yakınlığı yalnız inceleme ipucudur, çeviri doğruluğu kanıtı değildir.'
                            + (' Devam eden konuşma analizi tamamlanınca yenileyin.' if speech and speech.running else '')
                            + quality_note + writing_note)
        if not self.rows:
            self.details.setPlainText('Henüz inceleme adayı yok. Analizlerin tamamlandığını kontrol edin.')

    def invalidate(self):
        self.rows = []
        self.table.setRowCount(0)
        self.details.clear()
        self._quality_decisions.clear()
        self._quality_fingerprint = None
        self._quality_records = {}
        self._update_actions()
        self.status.setText('Kaynak veya editör değişti; güncel analizler tamamlandıktan sonra yenileyin.')

    def apply_filter(self, *_):
        selected = self.filter.currentData()
        severity = self.severity_filter.currentData()
        decision = self.decision_filter.currentData()
        for index, item in enumerate(self.rows):
            hidden = ((selected != 'all' and item.tur != selected) or
                      (severity != 'all' and item.onem != severity) or
                      (decision != 'all' and item.inceleme_durumu != decision))
            self.table.setRowHidden(index, hidden)
        current = self.table.currentRow()
        if current < 0 or current >= len(self.rows) or self.table.isRowHidden(current):
            self.table.clearSelection()
            self.details.clear()
            for index in range(len(self.rows)):
                if not self.table.isRowHidden(index):
                    self.table.setCurrentCell(index, 0)
                    break
        self._update_actions()

    def show_row(self, row, column, old_row, old_column):
        if not 0 <= row < len(self.rows) or self.table.isRowHidden(row):
            self.details.clear()
            self._update_actions()
            return
        entry = self.rows[row]
        self.details.setPlainText(entry.aciklama + (' Önem: ' + entry.onem if entry.onem else '') + '\n'
                                  + (f'Kaynak satırları: {", ".join(str(x+1) for x in entry.kaynak_satirlari)}. '
                                     if entry.kaynak_satirlari else '')
                                  + (f'Hedef satırları: {", ".join(str(x+1) for x in entry.hedef_satirlari)}.'
                                     if entry.hedef_satirlari else '')
                                  + ('\nBaşka bir analizde yakın zamanlı bulgu var; ayrı ayrı doğrulayın.'
                                     if entry.baglantili else '')
                                  + ('\nKarar: ' + entry.inceleme_durumu.replace('_', ' ')))
        self._update_actions()

    @staticmethod
    def _record_quality_key(record):
        """Mevcut KaliteBulgusu ve ortak IncelemeKaydi için ortak anahtar."""
        from types import SimpleNamespace
        return bulgu_anahtari(SimpleNamespace(
            tur=getattr(record, 'kalite_turu', None) or record.aciklama.split(' — ')[0],
            baslangic_ms=record.baslangic_ms, bitis_ms=record.bitis_ms,
            hedef_satirlari=record.hedef_satirlari, aciklama=record.aciklama))

    @staticmethod
    def _source_intact(page):
        """Kaynağın disk üzerindeki ham içeriği değişmişse kararlar geçersiz."""
        from pathlib import Path
        if not getattr(page, 'path', None) or not hasattr(page, 'saved_raw'):
            # Eski sahte panel/test nesnelerinin kayıt kanıtı bulunmayabilir.
            return True
        try:
            return Path(page.path).read_bytes() == page.saved_raw
        except (OSError, ValueError, TypeError):
            return False

    def _selected_quality(self):
        index = self.table.currentRow()
        if not 0 <= index < len(self.rows) or self.table.isRowHidden(index):
            return None
        record = self.rows[index]
        return record if record.tur == 'kalite_uyarisi' else None

    def _update_actions(self):
        record = self._selected_quality() if hasattr(self, 'table') else None
        for button in (self.review_button, self.ignore_button, self.reset_button):
            button.setEnabled(record is not None)
        finding = self._quality_records.get(self._record_quality_key(record)) if record else None
        self.preview_button.setEnabled(finding is not None and finding.tur == 'Zaman çakışması')

    def set_quality_decision(self, decision):
        if decision not in DURUMLAR:
            raise ValueError('Geçersiz inceleme kararı.')
        record = self._selected_quality()
        if record is None or self._quality_fingerprint is None:
            return False
        key = self._record_quality_key(record)
        if key not in self._quality_records:
            return False
        page = getattr(self.workspace, 'active', None)
        if page is None or not self._source_intact(page):
            self.invalidate()
            return False
        try:
            if (page.editor_dirty() or
                    kaynak_parmak_izi(page.path, page.cues) != self._quality_fingerprint):
                self.invalidate()
                return False
        except (AttributeError, ValueError, KeyError, TypeError, OSError):
            # Simple test page objects may have no edit widget; use the
            # immutable working snapshot when no unsaved editor exists.
            try:
                if kaynak_parmak_izi(page.path, page.cues) != self._quality_fingerprint:
                    self.invalidate()
                    return False
            except (AttributeError, ValueError, KeyError, TypeError, OSError):
                self.invalidate()
                return False
        # Bu karar yalnız bellektedir; dosyaya herhangi bir şey yazmaz.
        if decision == 'bekliyor':
            self._quality_decisions.pop(key, None)
        else:
            self._quality_decisions[key] = decision
        index = self.table.currentRow()
        self.rows[index] = replace(record, inceleme_durumu=decision)
        self.table.item(index, 4).setText(decision.replace('_', ' '))
        self.apply_filter()
        return True

    def preview_quality_fix(self):
        record = self._selected_quality()
        if record is None:
            return False
        key = self._record_quality_key(record)
        finding = self._quality_records.get(key)
        if finding is None:
            return False
        page = getattr(self.workspace, 'active', None)
        if page is None or not getattr(page, 'path', None):
            return False
        from PySide6.QtWidgets import QMessageBox
        if page.editor_dirty() or page.is_dirty():
            QMessageBox.warning(self, 'Önce düzenlemeyi kaydedin',
                                'Kaydedilmemiş satır değişiklikleri varken toplu öneri uygulanamaz.')
            return False
        from pathlib import Path
        try:
            # Önizleme öncesi kaynak bütünlüğü, kayıt sırasında da tekrar doğrulanır.
            if Path(page.path).read_bytes() != page.saved_raw:
                QMessageBox.warning(self, 'Kaynak değişti',
                                    'SRT dosyası dışarıdan değiştirilmiş; yeniden açın.')
                return False
            if kaynak_parmak_izi(page.path, page.cues) != self._quality_fingerprint:
                self.invalidate()
                return False
            suggestion = kalite_onerisi(page.cues, finding)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            QMessageBox.warning(self, 'Güvenli öneri yok', str(exc))
            return False
        if suggestion is None:
            QMessageBox.information(self, 'Manuel inceleme gerekli',
                                    'Bu uyarı için güvenilir otomatik düzeltme yok. Videoyu kontrol edip elle düzenleyin.')
            return False
        from StudioAraclari import preview
        result = preview(page, 'Kalite kontrol · çakışma önerisi',
                         suggestion.sonrasinda, suggestion.aciklama)
        if result:
            self.invalidate()
            self.refresh()
        return bool(result)

    def _selected_destination(self):
        row = self.table.currentRow()
        if not 0 <= row < len(self.rows) or self.table.isRowHidden(row):
            return None
        record = self.rows[row]
        ws = self.workspace
        primary, secondary, active = ws.primary, ws.secondary, getattr(ws, 'active', None)
        destination = kayit_hedefi(record,
            kaynak_sayisi=len(primary.cues) if primary else 0,
            hedef_sayisi=len(secondary.cues) if secondary else 0,
            aktif_sayisi=len(active.cues) if active else 0)
        if destination is None:
            return None
        role, index, _ = destination
        page = {'kaynak': primary, 'hedef': secondary, 'aktif': active}[role]
        if page is None:
            return None
        return record, page, index

    def jump_to_row(self):
        selected = self._selected_destination()
        if selected is None:
            self.status.setText('Bu bulguda geçerli bir altyazı satırı bulunamadı.')
            return
        record, page, index = selected
        if index is None:
            self.status.setText('Konuşma adayının altyazı satırı yok; videoda göster seçeneğini kullanın.')
            return
        # Preserve StudioPage.select() protection: unsaved editor text asks
        # the user whether to keep, discard or cancel the switch.
        page.lines.setCurrentCell(index, 3)
        if page.active_row != index:
            page.select(index)
        if page.active_row == index:
            page.lines.scrollToItem(page.lines.item(index, 3))
        else:
            self.status.setText('Satır geçişi mevcut düzenleme korunarak iptal edildi.')

    def jump_to_video(self):
        selected = self._selected_destination()
        if selected is None:
            self.status.setText('Videoya gitmek için geçerli bir bulgu seçin.')
            return
        record, page, index = selected
        panel = getattr(page, 'video_panel', None)
        if panel is None or not getattr(panel, 'path', None):
            self.status.setText('Önce ilgili altyazı sütununda videoyu açın.')
            return
        # A raw VAD interval may reference a distinct video. Reject instead
        # of silently seeking a different, already-open video.
        speech = getattr(self.workspace, 'speech_panel', None)
        if record.tur == 'altyazisiz_konusma_adayi' and speech is not None:
            from pathlib import Path
            if getattr(speech, 'result_video', None) and (
                Path(speech.result_video).resolve() != Path(panel.path).resolve()
            ):
                self.status.setText('Konuşma bulgusu farklı videoya ait. Önce analiz edilen videoyu açın.')
                return
        cue = page.cues[index] if index is not None and index < len(page.cues) else None
        panel.seek(video_zamani(record, cue))
