"""Optional proposal UI for existing Subtitle Studio; no implicit save or network."""
from pathlib import Path
from PySide6 import QtWidgets as W
from Faz6AltyaziOnerileri import LocalEndpoint, matching_subtitle, propose_local, read_report


class SuggestionReportDialog(W.QDialog):
    def __init__(self, page, report):
        super().__init__(page)
        self.page, self.report = page, report
        self.setWindowTitle('Harici altyazı önerileri — salt okunur')
        self.resize(840, 580)
        outer = W.QVBoxLayout(self)
        note = W.QLabel('Yalnızca sürümlü ve mevcut SRT dosyasının SHA-256 özetiyle eşleşen JSON önerileri aktarılabilir.\n'
                        'SRT/VTT ve diğer raporlar inceleme amaçlıdır. Video Rip Studio gerekli değildir.')
        note.setWordWrap(True); outer.addWidget(note)
        filters = W.QHBoxLayout()
        self.status_filter = W.QComboBox(); self.status_filter.addItem('Tüm durumlar', None)
        for value in sorted({str(cue.get('status', 'inceleme')) for cue in report['cues']}):
            self.status_filter.addItem(value, value)
        self.kind_filter = W.QComboBox(); self.kind_filter.addItem('Tüm türler', None)
        for value in sorted({str(cue.get('kind', cue.get('type', 'belirsiz'))) for cue in report['cues']}):
            self.kind_filter.addItem(value, value)
        self.from_ms = W.QSpinBox(); self.from_ms.setRange(0, 864000000); self.from_ms.setSuffix(' ms başlangıç ≥')
        self.to_ms = W.QSpinBox(); self.to_ms.setRange(0, 864000000); self.to_ms.setValue(864000000); self.to_ms.setSuffix(' ms bitiş ≤')
        filters.addWidget(self.status_filter); filters.addWidget(self.kind_filter)
        filters.addWidget(self.from_ms); filters.addWidget(self.to_ms)
        outer.addLayout(filters)
        self.table = W.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(('Başlangıç', 'Bitiş', 'Kaynak metin', 'Önerilen metin'))
        self.table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(True)
        outer.addWidget(self.table)
        self.details = W.QPlainTextEdit(); self.details.setReadOnly(True); outer.addWidget(self.details)
        self.table.itemSelectionChanged.connect(self.detail)
        self.status_filter.currentIndexChanged.connect(self.refresh)
        self.kind_filter.currentIndexChanged.connect(self.refresh)
        self.from_ms.valueChanged.connect(self.refresh)
        self.to_ms.valueChanged.connect(self.refresh)
        row = W.QHBoxLayout()
        self.transfer = W.QPushButton('Öneriyi seçili satırda önizle')
        self.transfer.clicked.connect(self.preview)
        self.transfer.setEnabled(bool(report.get('subtitle_sha256')))
        row.addWidget(self.transfer)
        close = W.QPushButton('Kapat'); close.clicked.connect(self.reject); row.addWidget(close)
        outer.addLayout(row)
        self.visible_cues = []
        self.refresh()

    def refresh(self, *_):
        status = self.status_filter.currentData()
        kind = self.kind_filter.currentData()
        lower, upper = self.from_ms.value(), self.to_ms.value()
        self.visible_cues = [cue for cue in self.report['cues']
                             if (status is None or cue.get('status', 'inceleme') == status)
                             and (kind is None or cue.get('kind', cue.get('type', 'belirsiz')) == kind)
                             and cue['start_ms'] >= lower and cue['end_ms'] <= upper]
        self.table.setRowCount(len(self.visible_cues))
        for i, cue in enumerate(self.visible_cues):
            for j, value in enumerate((cue['start_ms'], cue['end_ms'], cue['source_text'], cue['suggested_text'])):
                self.table.setItem(i, j, W.QTableWidgetItem(str(value)))
        self.details.clear()
        if self.visible_cues:
            self.table.selectRow(0)
            self.detail()

    def detail(self):
        idx = self.table.currentRow()
        if 0 <= idx < len(self.visible_cues):
            row = self.visible_cues[idx]
            self.details.setPlainText('Kaynak:\n'+row['source_text']+'\n\nÖneri:\n'+row['suggested_text']+
                                      '\n\nDurum: '+row['status']+
                                      '\nTür: '+str(row.get('kind', row.get('type', 'belirsiz'))))

    def preview(self):
        from Faz6AltyaziOnerileri import validate_proposal
        index = self.table.currentRow()
        page = self.page
        if not 0 <= index < len(self.visible_cues) or not 0 <= page.active_row < len(page.cues):return
        if not matching_subtitle(self.report, page.path) or page.is_dirty():
            W.QMessageBox.warning(self,'Kaynak doğrulanamadı','SRT özeti uyuşmuyor veya editörde kaydedilmemiş değişiklikler var.');return
        candidate = self.visible_cues[index]
        active = page.cues[page.active_row]
        if abs(candidate['start_ms']-active['start']) > 1500 or abs(candidate['end_ms']-active['end']) > 1500:
            W.QMessageBox.warning(self,'Zaman uyuşmazlığı','Öneri seçili altyazı satırının zamanı ile uyuşmuyor.');return
        proposed = candidate['suggested_text']
        try: proposed = validate_proposal(page.text.toPlainText(), proposed)
        except ValueError as error:
            W.QMessageBox.warning(self,'Öneri uygun değil',str(error));return
        if W.QMessageBox.question(self,'Öneriyi önizle',
            'Önce:\n'+page.text.toPlainText()+'\n\nSonra:\n'+proposed+
            '\n\nYalnızca satır editöründe görüntülensin mi? Kaydetme yapılmaz.',
            W.QMessageBox.StandardButton.Yes|W.QMessageBox.StandardButton.No,
            W.QMessageBox.StandardButton.No) != W.QMessageBox.StandardButton.Yes:return
        page.text.setPlainText(proposed)
        self.accept()


def open_report(page):
    filename, _ = W.QFileDialog.getOpenFileName(page,'Öneri raporu seç','','SRT / VTT / JSON (*.srt *.vtt *.json)')
    if not filename:return
    try: report = read_report(Path(filename))
    except (OSError,ValueError) as error:
        W.QMessageBox.warning(page,'Öneri raporu okunamadı',str(error));return
    dialog = SuggestionReportDialog(page,report)
    try: dialog.exec()
    finally: dialog.deleteLater()


def translate_local(page):
    """Explicit, opt-in local connection; draft stays in row editor until user commits."""
    dialog = W.QDialog(page)
    dialog.setWindowTitle('Yerel çeviri önerisi (isteğe bağlı)')
    layout = W.QFormLayout(dialog)
    url = W.QLineEdit('http://127.0.0.1:11434/api/chat')
    model = W.QLineEdit();model.setPlaceholderText('Kurulu model adı')
    layout.addRow('Yerel API adresi',url);layout.addRow('Model',model)
    note = W.QLabel('Metin yalnızca Çevir düğmesine basınca belirtilen localhost sunucusuna gönderilir.\n'
                    'Harici sunucu, otomatik kayıt ve model kurulumu yoktur.')
    note.setWordWrap(True);layout.addRow(note)
    buttons = W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addRow(buttons)
    try:
        if dialog.exec()!=W.QDialog.DialogCode.Accepted:return
        try: endpoint = LocalEndpoint(url.text().strip(),model.text().strip())
        except ValueError as error:
            W.QMessageBox.warning(page,'Yerel bağlantı',str(error));return
    finally:dialog.deleteLater()
    cursor = page.text.textCursor()
    original_text = page.text.toPlainText()
    selected = cursor.hasSelection()
    original = cursor.selectedText().replace('\u2029','\n') if selected else original_text
    if not original.strip():
        W.QMessageBox.information(page,'Çeviri','Önce bir metin seçin.');return
    start,end = cursor.selectionStart(),cursor.selectionEnd()
    row, source, cues = page.active_row, page.path, page.cues
    # Read-only preceding and following cues provide context without leaking entire subtitle.
    before = cues[row-1]['text'] if row > 0 and row < len(cues) else ''
    after = cues[row+1]['text'] if 0 <= row < len(cues)-1 else ''
    def work(cancel,progress):
        if cancel.is_set(): return None
        progress('Yerel çeviri önerisi alınıyor…')
        proposed = propose_local(endpoint, original, before, after)
        return None if cancel.is_set() else proposed
    def done(proposed):
        if proposed is None:return
        if page.path!=source or page.cues is not cues or page.active_row!=row or page.text.toPlainText()!=original_text:
            W.QMessageBox.warning(page,'Kaynak değişti','İşlem sırasında açık altyazı değişti; öneri uygulanmadı.');return
        if W.QMessageBox.question(page,'Yerel öneriyi önizle',
            'Önce:\n'+original+'\n\nSonra:\n'+proposed+
            '\n\nYalnızca editörde gösterilsin mi? Dosyaya yazılmaz.',
            W.QMessageBox.StandardButton.Yes|W.QMessageBox.StandardButton.No,
            W.QMessageBox.StandardButton.No)!=W.QMessageBox.StandardButton.Yes:return
        editor=page.text.textCursor()
        if selected:
            editor.setPosition(start);editor.setPosition(end,editor.MoveMode.KeepAnchor);editor.insertText(proposed)
        else:page.text.setPlainText(proposed)
    page.owner.run_task(work,done)
