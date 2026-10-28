"""Lossless subtitle encoding copies; source bytes are never replaced."""
from pathlib import Path
from SrtBicimi import decode
from GuvenliDosya import exclusive_write

ENCODINGS = {'UTF-8 (önerilen)': 'utf-8-sig', 'Windows Türkçe (1254)': 'cp1254'}


def convert(raw, target):
    if target not in ENCODINGS.values():
        raise ValueError('Desteklenmeyen hedef kodlama.')
    text, source = decode(raw)
    if '\ufffd' in text:
        raise ValueError('Metinde bozuk karakter işareti var. Dönüşüm kayıp harfleri onaramaz.')
    try:
        payload = text.encode(target, errors='strict')
    except UnicodeEncodeError as error:
        raise ValueError('Bazı karakterler Windows Türkçe kodlamasında yok. UTF-8 seçin; kaynak değiştirilmedi.') from error
    if payload.decode(target, errors='strict') != text:
        raise ValueError('Karakter doğrulaması başarısız; kopya oluşturulmadı.')
    return text, payload, source


def save_copy(source, target, expected_raw, target_encoding):
    source, target = Path(source), Path(target)
    if source.resolve() == target.resolve():
        raise ValueError('Özgün dosyanın üzerine yazılmaz. Farklı bir kopya adı seçin.')
    if source.is_symlink() or not source.is_file() or source.read_bytes() != expected_raw:
        raise ValueError('Kaynak dosya değişti veya artık erişilemiyor. Yeniden açıp kontrol edin.')
    _, payload, _ = convert(expected_raw, target_encoding)
    return exclusive_write(target, payload)


def open_dialog(page):
    from PanelWidgets import W
    if not page.path or page.path.suffix.lower() != '.srt':
        page.owner.statusBar().showMessage('Önce bir SRT altyazısı açın.', 6000)
        return
    if page.is_dirty():
        page.owner.show_notice('Kaydedilmemiş düzenleme var', 'Önce düzenlemelerinizi kaydedin; kodlama kopyası kayıtlı içerikten hazırlanır.')
        return
    try:
        raw = page.path.read_bytes()
        if raw != page.saved_raw:
            raise ValueError('Dosya dışarıdan değişti. Yeniden açıp kontrol edin.')
        text, source = decode(raw)
    except Exception as error:
        page.owner.show_notice('Kodlama okunamadı', str(error))
        return
    dialog = W.QDialog(page); dialog.setWindowTitle('Altyazı kodlaması'); dialog.resize(620, 440)
    layout = W.QVBoxLayout(dialog)
    source_name = 'Windows Türkçe (1254)' if source == 'cp1254' else source.upper()
    layout.addWidget(W.QLabel('Okunan kodlama: ' + source_name))
    layout.addWidget(W.QLabel('Kopyanın kodlaması'))
    choice = W.QComboBox(); choice.addItems(ENCODINGS); choice.setAccessibleName('Altyazı kopyasının kodlaması'); layout.addWidget(choice)
    preview = W.QPlainTextEdit(); preview.setReadOnly(True); preview.setAccessibleName('Kodlama dönüşümü sonrası altyazı önizlemesi'); layout.addWidget(preview, 1)
    message = W.QLabel(); message.setWordWrap(True); layout.addWidget(message)
    note = W.QLabel('Türkçe harfleri kontrol edin. Zamanlar, satırlar ve biçim etiketleri korunur; özgün dosya değişmez. Önceden bozulmuş metni bu işlem otomatik onarmaz.')
    note.setWordWrap(True); layout.addWidget(note)
    row = W.QHBoxLayout(); close = W.QPushButton('Vazgeç'); save = W.QPushButton('Ayrı kopya kaydet')
    close.clicked.connect(dialog.reject); row.addWidget(close); row.addStretch(); row.addWidget(save); layout.addLayout(row)
    def refresh(*_):
        try:
            result, _, _ = convert(raw, ENCODINGS[choice.currentText()])
            preview.setPlainText(result); message.setText('Karakter doğrulaması başarılı.'); save.setEnabled(True)
        except ValueError as error:
            preview.setPlainText(text); message.setText(str(error)); save.setEnabled(False)
    def write():
        encoding = ENCODINGS[choice.currentText()]; suffix = 'utf8' if encoding == 'utf-8-sig' else 'windows-tr'
        suggested = page.path.with_name(page.path.stem + '.' + suffix + '.srt')
        name, _ = W.QFileDialog.getSaveFileName(dialog, 'Kodlama kopyasını kaydet', str(suggested), 'SRT altyazısı (*.srt)')
        if not name: return
        target = Path(name)
        if target.suffix.lower() != '.srt': target = Path(str(target) + '.srt')
        try:
            save_copy(page.path, target, raw, encoding)
            page.owner.statusBar().showMessage('Kodlama kopyası oluşturuldu: ' + str(target), 8000); dialog.accept()
        except Exception as error: message.setText(str(error))
    choice.currentTextChanged.connect(refresh); save.clicked.connect(write); refresh()
    dialog.encoding_choice = choice; dialog.encoding_preview = preview; dialog.encoding_save = save
    dialog.exec()
    return dialog
