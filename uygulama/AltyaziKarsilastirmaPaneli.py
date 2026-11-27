"""Salt okunur iki altyazı karşılaştırma inceleme paneli."""
from PySide6 import QtCore as C, QtWidgets as W
from AltyaziKarsilastirma import karsilastir
from EksikCeviriAnalizi import adaylari_bul
from SenkronizasyonOnKontrol import olasi_sabit_kayma
from KurguFpsOnKontrol import zaman_tabani_uyarilari
from KarsilastirmaAktarim import aktarim_onizle

DURUMLAR = {
    'eslesti': 'Eşleşti',
    'kaynak_eksik': 'Hedefte karşılığı yok',
    'hedef_fazla': 'Hedefte ek satır',
    'belirsiz': 'Eşleşme belirsiz',
}
GUVEN = {'yuksek': 'Yüksek', 'orta': 'Orta', 'dusuk': 'Düşük', 'yok': '—'}


def _time(ms):
    ms = max(0, int(ms))
    return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000:03}'


def _indices(values):
    return ', '.join(str(i + 1) for i in values) if values else '—'


def _preview(cues, indices):
    return '\n'.join(f'{i + 1}. {cues[i]["text"]}' for i in indices)


class KarsilastirmaPaneli(W.QWidget):
    """Önizleme ile sınırlandırılmıştır; kaynak veya hedefi asla yazmaz."""

    def __init__(self, primary, secondary, parent=None):
        super().__init__(parent)
        self.primary, self.secondary = primary, secondary
        self.results = []
        self.candidates = []
        self.manual_anchors = []
        self.comparison_fingerprint = None
        self.kayma_onerisi = None
        self.zaman_tabani_uyarilari = []
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)
        controls = W.QHBoxLayout()
        controls.addWidget(W.QLabel('Hedef zaman kayması (ms):'))
        self.offset = W.QSpinBox()
        self.offset.setRange(-120000, 120000)
        self.offset.setSingleStep(100)
        self.offset.setAccessibleName('Hedef altyazı zaman kayması')
        controls.addWidget(self.offset)
        controls.addWidget(W.QLabel('FPS ölçeği:'))
        self.scale = W.QComboBox()
        for label, value in [('1:1', 1.), ('25 → 24', 25/24), ('24 → 25', 24/25),
                             ('23.976 → 25', (24000/1001)/25), ('25 → 23.976', 25/(24000/1001))]:
            self.scale.addItem(label, value)
        controls.addWidget(self.scale)
        self.refresh_button = W.QPushButton('Karşılaştır')
        self.refresh_button.clicked.connect(self.refresh)
        controls.addWidget(self.refresh_button)
        controls.addStretch(1)
        layout.addLayout(controls)
        self.summary = W.QLabel('Karşılaştırma için iki ayrı SRT açın.')
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.only_candidates = W.QCheckBox('Yalnız olası eksik çevirileri ve belirsiz eşleşmeleri göster')
        self.only_candidates.setAccessibleName('Yalnız inceleme adayları')
        self.only_candidates.toggled.connect(self.apply_filter)
        layout.addWidget(self.only_candidates)
        self.table = W.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(['Zaman', 'Kaynak satır', 'Hedef satır', 'Durum', 'Güven'])
        self.table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(100)
        self.table.setAccessibleName('Altyazı karşılaştırma sonuçları')
        self.table.currentCellChanged.connect(self.show_row)
        layout.addWidget(self.table, 1)
        actions = W.QHBoxLayout()
        actions.addWidget(W.QLabel('Manuel kaynak satır:'))
        self.manual_source = W.QSpinBox()
        self.manual_source.setRange(1, 999999)
        actions.addWidget(self.manual_source)
        actions.addWidget(W.QLabel('Hedef satır:'))
        self.manual_target = W.QSpinBox()
        self.manual_target.setRange(1, 999999)
        actions.addWidget(self.manual_target)
        self.anchor_button = W.QPushButton('Eşleştirme noktası ekle')
        self.anchor_button.clicked.connect(self.add_anchor)
        actions.addWidget(self.anchor_button)
        self.anchors_clear = W.QPushButton('Noktaları temizle')
        self.anchors_clear.clicked.connect(self.clear_anchors)
        actions.addWidget(self.anchors_clear)
        layout.addLayout(actions)
        transfers = W.QHBoxLayout()
        self.jump_button = W.QPushButton('Seçili satıra git')
        self.jump_button.clicked.connect(self.jump_to_row)
        transfers.addWidget(self.jump_button)
        self.text_transfer_button = W.QPushButton('Kaynak metni hedefe öner')
        self.text_transfer_button.clicked.connect(lambda: self.transfer('metin'))
        transfers.addWidget(self.text_transfer_button)
        self.time_transfer_button = W.QPushButton('Kaynak zamanını hedefe öner')
        self.time_transfer_button.clicked.connect(lambda: self.transfer('zaman'))
        transfers.addWidget(self.time_transfer_button)
        layout.addLayout(transfers)
        self.details = W.QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(90)
        self.details.setPlaceholderText('İncelemek için bir eşleşme seçin.')
        layout.addWidget(self.details)
        self.setMinimumWidth(0)

    def invalidate(self):
        self.results = []
        self.candidates = []
        self.table.setRowCount(0)
        self.details.clear()
        self.manual_anchors = []
        self.comparison_fingerprint = None
        self.kayma_onerisi = None
        self.zaman_tabani_uyarilari = []
        self.summary.setText('Dosya veya editör değişti. Güncel sonuç için Karşılaştır’a basın.')

    def refresh(self):
        self.results = []
        self.candidates = []
        self.table.setRowCount(0)
        self.details.clear()
        self.comparison_fingerprint = None
        self.kayma_onerisi = None
        self.zaman_tabani_uyarilari = []
        source, target = self.primary, self.secondary
        if not source or not target or not source.path or not target.path:
            self.summary.setText('Karşılaştırma için iki ayrı SRT açın.')
            return
        if source.path.resolve() == target.path.resolve():
            self.summary.setText('Aynı dosya iki tarafta karşılaştırılamaz.')
            return
        try:
            pending = any(page.editor_dirty() for page in (source, target))
            self.results = karsilastir(source.cues, target.cues,
                                      kayma_ms=self.offset.value(),
                                      olcek=self.scale.currentData(),
                                      manuel_noktalar=self.manual_anchors)
        except (ValueError, TypeError, OSError) as error:
            self.summary.setText('Karşılaştırma yapılamadı: ' + str(error))
            return
        import copy
        self.comparison_fingerprint = (copy.deepcopy(source.cues), copy.deepcopy(target.cues))
        self.candidates = adaylari_bul(self.results)
        # Salt okunur ön kontrol: öneriyi hiçbir zaman kendiliğinden uygulama.
        # Manuel eşleştirme noktaları kullanılmışsa otomatik öneri göstermeyelim.
        try:
            self.kayma_onerisi = (None if self.manual_anchors else
                                  olasi_sabit_kayma(source.cues, target.cues,
                                      olcek=self.scale.currentData(),
                                      mevcut_kayma_ms=self.offset.value()))
        except (ValueError, TypeError):
            self.kayma_onerisi = None
        # Salt okunur, muhafazakâr FPS/kurgu ön kontrolü.
        try:
            self.zaman_tabani_uyarilari = ([] if self.manual_anchors else
                zaman_tabani_uyarilari(source.cues, target.cues,
                    mevcut_olcek=self.scale.currentData(), kayma_ms=self.offset.value()))
        except (ValueError, TypeError):
            self.zaman_tabani_uyarilari = []
        # FPS / kurgu / kayma güvenilir değilken eksik çeviri iddiasını düşür.
        from EksikCeviriAnalizi import belirsizlikle_isaretle
        self.candidates = belirsizlikle_isaretle(
            self.candidates, sabit_kayma_suphesi=self.kayma_onerisi is not None,
            zaman_tabani_suphesi=bool(self.zaman_tabani_uyarilari))
        counts = {key: sum(item.durum == key for item in self.results) for key in DURUMLAR}
        suffix = ' Kaydedilmemiş satır düzenlemeleri analize dahil değil.' if pending else ''
        self.summary.setText(f'{len(self.results)} eşleşme grubu · '
                             f'{counts["eslesti"]} eşleşti · {counts["kaynak_eksik"]} hedefte yok · '
                             f'{counts["hedef_fazla"]} hedefte ek · {counts["belirsiz"]} belirsiz.'
                             + f' İnceleme adayı: {len(self.candidates)}.' + suffix +
                             (f' Olası sabit zaman kayması: {self.kayma_onerisi.kayma_ms:+d} ms '
                              f'({self.kayma_onerisi.baslangicta_eslesen} → '
                              f'{self.kayma_onerisi.onerilen_eslesen} güçlü eşleşme). '
                              'Bu yalnız öneridir; uygulanmaz.'
                              if self.kayma_onerisi else '') +
                             ''.join(' ' + item.aciklama for item in self.zaman_tabani_uyarilari))
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self.results))
        for row, result in enumerate(self.results):
            cells = (_time(result.baslangic_ms) + ' – ' + _time(result.bitis_ms),
                     _indices(result.kaynak), _indices(result.hedef),
                     DURUMLAR[result.durum], GUVEN[result.guven])
            for col, value in enumerate(cells):
                item = W.QTableWidgetItem(value)
                self.table.setItem(row, col, item)
        self.apply_filter()
        if self.results:
            for index in range(len(self.results)):
                if not self.table.isRowHidden(index):
                    self.table.setCurrentCell(index, 0)
                    break
        summary = getattr(self.parent(), 'review_summary_panel', None)
        if summary is not None and summary.isVisible():
            summary.refresh()

    def apply_filter(self, *_):
        candidate_indices = {item.eslesme_indisi for item in self.candidates}
        for index in range(self.table.rowCount()):
            self.table.setRowHidden(index, self.only_candidates.isChecked() and index not in candidate_indices)
        if self.only_candidates.isChecked() and (not self.results or
                self.table.currentRow() not in candidate_indices):
            self.table.clearSelection()
            self.details.clear()

    def show_row(self, row, column, old_row, old_column):
        if not 0 <= row < len(self.results):
            self.details.clear()
            return
        match = self.results[row]
        candidate = next((item for item in self.candidates if item.eslesme_indisi == row), None)
        note = ('İnceleme uyarısı: ' + candidate.aciklama + '\n\n') if candidate else ''
        self.details.setPlainText(note + 'Kaynak:\n' + (_preview(self.primary.cues, match.kaynak) or '—') +
                                  '\n\nHedef:\n' + (_preview(self.secondary.cues, match.hedef) or '—'))

    def add_anchor(self):
        pair = (self.manual_source.value() - 1, self.manual_target.value() - 1)
        current = list(self.manual_anchors)
        current.append(pair)
        try:
            # Validation is performed by the engine; do not keep invalid anchors.
            karsilastir(self.primary.cues, self.secondary.cues,
                        kayma_ms=self.offset.value(), olcek=self.scale.currentData(),
                        manuel_noktalar=current)
        except (ValueError, TypeError, AttributeError) as exc:
            W.QMessageBox.warning(self, 'Eşleştirme noktası', str(exc))
            return
        self.manual_anchors = sorted(current)
        self.refresh()
        self.summary.setText(self.summary.text() +
                             f' {len(self.manual_anchors)} manuel eşleştirme noktası etkin.')

    def clear_anchors(self):
        self.manual_anchors = []
        self.refresh()

    def _selected_pair(self):
        index = self.table.currentRow()
        if (self.comparison_fingerprint is None or
                self.comparison_fingerprint != (self.primary.cues, self.secondary.cues)):
            return None
        if not 0 <= index < len(self.results) or self.table.isRowHidden(index):
            return None
        match = self.results[index]
        if (not match.kaynak or not match.hedef or
                any(i >= len(self.primary.cues) for i in match.kaynak) or
                any(i >= len(self.secondary.cues) for i in match.hedef)):
            return None
        return match

    def jump_to_row(self):
        match = self._selected_pair()
        if match is None:
            self.summary.setText('İki tarafında da satır bulunan bir eşleşme seçin.')
            return
        for page, index in ((self.primary, match.kaynak[0]),
                            (self.secondary, match.hedef[0])):
            if not hasattr(page, 'lines'):
                continue
            page.lines.setCurrentCell(index, 3)
            if page.active_row != index:
                page.select(index)

    def transfer(self, tur):
        match = self._selected_pair()
        if match is None or len(match.kaynak) != 1 or len(match.hedef) != 1:
            self.summary.setText('Aktarım için her iki tarafta birer satır içeren eşleşme seçin.')
            return
        source_index, target_index = match.kaynak[0], match.hedef[0]
        source, target = self.primary, self.secondary
        if not all(hasattr(target, name) for name in ('snapshot', 'render')):
            self.summary.setText('Hedef editör değişiklik kabul etmiyor.')
            return
        # Do not implicitly commit the current in-progress editor or silently
        # overwrite a source row whose unsaved text was not compared.
        if (hasattr(target, 'editor_dirty') and target.editor_dirty()) or (
                hasattr(source, 'editor_dirty') and source.editor_dirty()):
            W.QMessageBox.warning(self, 'Aktarım engellendi',
                'Önce açık satırdaki düzenlemeyi kaydedin veya geri alın; ardından yeniden karşılaştırın.')
            return
        # Loaded editor fingerprints must still match disk before transfer.
        # Unsaved in-memory changes remain safe; do not overwrite externally
        # changed files even indirectly through a later save.
        for page in (source, target):
            saved = getattr(page, 'saved_raw', None)
            if saved is not None and getattr(page, 'path', None):
                try:
                    if page.path.is_symlink() or page.path.read_bytes() != saved:
                        raise ValueError('Kaynak dosya dışarıdan değişti; yeniden açıp karşılaştırın.')
                except OSError as exc:
                    W.QMessageBox.warning(self, 'Aktarım engellendi', str(exc))
                    return
                except ValueError as exc:
                    W.QMessageBox.warning(self, 'Aktarım engellendi', str(exc))
                    return
        original = target.cues[target_index]
        try:
            candidate = aktarim_onizle(source.cues[source_index], original, tur=tur,
                                       kayma_ms=self.offset.value(),
                                       olcek=self.scale.currentData())
            from AltyaziAraclari import validate_cues
            preview = list(target.cues)
            preview[target_index] = candidate
            validate_cues(preview)
        except (ValueError, TypeError, KeyError) as exc:
            W.QMessageBox.warning(self, 'Aktarım engellendi', str(exc))
            return
        if candidate == original:
            self.summary.setText('Önerilen değer hedef satırla aynı.')
            return
        if tur == 'metin':
            details = (f'Hedef satır {target_index + 1}\n'
                       f'Önce:\n{original["text"]}\n\nSonra:\n{candidate["text"]}')
        else:
            details = (f'Hedef satır {target_index + 1}\n'
                       f'Önce: {_time(original["start"])} – {_time(original["end"])}\n'
                       f'Sonra: {_time(candidate["start"])} – {_time(candidate["end"])}')
        reply = W.QMessageBox.question(self, 'Aktarım önizlemesi — onay gerekli',
                  details + '\n\nBu değişiklik yalnız çalışma kopyasına uygulanacak; dosya kaydedilmeyecek.',
                  W.QMessageBox.StandardButton.Yes | W.QMessageBox.StandardButton.No,
                  W.QMessageBox.StandardButton.No)
        if reply != W.QMessageBox.StandardButton.Yes:
            return
        target.snapshot()
        target.cues[target_index] = candidate
        target.render()
        # Do not call StudioPage.autosave(): it writes the SRT immediately.
        # This operation stays in memory until the user explicitly saves.
        self.invalidate()
        # Existing evidence in the summary belongs to the old target text.
        workspace = self.parent()
        summary = getattr(workspace, 'review_summary_panel', None)
        if summary is not None:
            summary.invalidate()
