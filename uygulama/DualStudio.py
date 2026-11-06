"""Two independent subtitle editors and guarded multi-file saving."""
import copy
from pathlib import Path
from PySide6 import QtCore as C, QtWidgets as W
from AltyaziMotoru import save_srt_in_place
from SrtBicimi import decode
from AltyaziAraclari import validate_cues
from GuvenliDosya import atomic_write


def save_editors(editors):
    plans = []
    seen = set()
    for page in editors:
        if page.path is None:
            continue
        if getattr(page,'sub_origin',None) or getattr(page,'embedded_origin',None):
            raise ValueError('Çalışma kopyalarını önce her sütundaki SRT olarak kaydet ile dosyaya aktarın.')
        path = Path(page.path)
        key = str(path.resolve()).casefold()
        if key in seen:
            raise ValueError('Aynı altyazı iki sütunda birden kaydedilemez.')
        seen.add(key)
        if path.is_symlink() or not path.is_file() or path.read_bytes() != page.saved_raw:
            raise ValueError('Altyazı dışarıdan değişmiş; hiçbir dosya kaydedilmedi: '+path.name)
        cues = copy.deepcopy(page.cues)
        if 0 <= page.active_row < len(cues):
            cues[page.active_row] = page.editor_value()
        validate_cues(cues)
        _, encoding = decode(page.saved_raw)
        for cue in cues:
            cue['text'].encode(encoding)
        plans.append((page, path, page.saved_raw, cues))
    if not plans:
        raise ValueError('Önce altyazı ekleyin.')
    written = []
    try:
        for page, path, original, cues in plans:
            payload = save_srt_in_place(path, original, cues)
            written.append((page, path, original, cues, payload))
    except Exception as error:
        failed = []
        for page, path, original, cues, payload in reversed(written):
            try:
                if path.is_symlink() or path.read_bytes() != payload:
                    raise ValueError('Dosya işlem sırasında değişti.')
                atomic_write(path, original)
            except Exception:
                failed.append(str(path))
                # Keep the editor fingerprint consistent with whichever bytes remain.
                page.saved_raw = payload
        if failed:
            raise RuntimeError('Kaydetme tamamlanamadı. Geri alınamayan dosyaları kontrol edin: '+', '.join(failed)) from error
        raise
    for page, path, original, cues, payload in written:
        if cues != page.cues:
            page.snapshot()
        page.cues = cues
        page.saved_raw = payload
        page.saved_cues = copy.deepcopy(cues)
        page.render()
        panel = page.video_panel
        if panel is not None:
            panel.update_subtitle()
    return len(written)


class DualStudioWorkspace(W.QWidget):
    def __init__(self, owner, primary, review):
        super().__init__()
        self.owner, self.primary = owner, primary
        self.secondary = None
        self.active = primary
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        header = W.QHBoxLayout()
        from ModernArayuz import label, button
        header.addWidget(label('Altyazı Stüdyosu', 'title'), 1)
        self.dual_toggle = button('Yan yana düzenle', lambda: None)
        self.dual_toggle.setCheckable(True)
        self.dual_toggle.setEnabled(False)
        self.dual_toggle.setToolTip('İki farklı altyazıyı bağımsız sütunlarda açın.')
        self.dual_toggle.toggled.connect(self.toggle_dual)
        header.addWidget(self.dual_toggle)
        self.save_all_button = button('İkisini kaydet', self.save_all, 'primary')
        self.save_all_button.setToolTip('İki sütunu denetler; kaydetme hatasında tamamlanan yazmaları geri almaya çalışır.')
        header.addWidget(self.save_all_button)
        self.save_all_button.hide()
        layout.addLayout(header)
        self.columns = W.QSplitter(C.Qt.Orientation.Horizontal)
        self.columns.setChildrenCollapsible(False)
        self.primary_host, self.primary_scroll = self.make_column(primary, review)
        layout.addWidget(self.columns, 1)
        app = W.QApplication.instance()
        app.focusChanged.connect(self.focus_changed)

    @property
    def editors(self):
        return [self.primary] + ([self.secondary] if self.secondary else [])

    def make_column(self, page, review):
        page.column_workspace = self
        review.studio_page = page
        host = W.QSplitter(C.Qt.Orientation.Vertical)
        host.setChildrenCollapsible(False)
        host.addWidget(page)
        host.addWidget(review)
        review.hide()
        page.review_panel = review
        page.review_host = host
        scroll = W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(0)
        scroll.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Expanding)
        scroll.setWidget(host)
        self.columns.addWidget(scroll)
        return host, scroll

    def focus_changed(self, old, current):
        if current is None:
            return
        for page in self.editors:
            if current is page or page.isAncestorOf(current):
                self.active = page
                return

    def check_path(self, page, path):
        key = str(Path(path).resolve()).casefold()
        for other in self.editors:
            if other is not page and other.path and str(other.path.resolve()).casefold() == key:
                raise ValueError('Bu altyazı diğer sütunda açık. İki bağımsız sütun için farklı dosyalar seçin.')

    def editor_loaded(self, page, allow_auto=False):
        editable={str(p.resolve()).casefold() for p in self.primary.inputs if p.suffix.lower() in ('.srt','.sub')}
        # When the last subtitle is removed from both columns, do not leave
        # two blank editors and their scrollbars on screen.
        any_loaded=any(editor.path or editor.inputs for editor in self.editors)
        if not any_loaded and self.dual_toggle.isChecked():
            self.dual_toggle.setChecked(False)
            self.active=self.primary
        self.dual_toggle.setEnabled(len(editable)>=2)
        if allow_auto and page is self.primary and len(page.inputs) >= 2 and self.secondary is None:
            self.dual_toggle.setChecked(True)
        derived=any(getattr(p,'sub_origin',None) or getattr(p,'embedded_origin',None) for p in self.editors)
        self.save_all_button.setEnabled(len([p for p in self.editors if p.path]) == 2 and not derived)
        self.save_all_button.setToolTip('Çalışma kopyalarını önce her sütunda SRT olarak kaydedin.' if derived else 'İki dosyayı denetleyerek birlikte kaydet.')

    def toggle_dual(self, enabled):
        if enabled and self.secondary is None:
            from ModernArayuz import StudioPage
            from ModernModuller import ReviewPage
            from StudioAraclari import wire_studio
            page = StudioPage(self.owner, column=True)
            page._embedded_origins=dict(getattr(self.primary,'_embedded_origins',{}))
            page._sub_origins=dict(getattr(self.primary,'_sub_origins',{}))
            wire_studio(page)
            _, self.secondary_scroll = self.make_column(page, ReviewPage(self.owner))
            self.secondary = page
            candidates = [p for p in self.primary.inputs if p != self.primary.path and p.suffix.lower() in ('.srt','.sub')]
            if candidates:
                page.add_paths(candidates)
        if self.secondary:
            self.secondary_scroll.setVisible(enabled)
            if not enabled and self.secondary.video_panel is not None:
                self.secondary.video_panel.player.pause()
        self.save_all_button.setVisible(enabled)
        if enabled:
            self.columns.setSizes([600, 600])
        self.editor_loaded(self.secondary if self.secondary else self.primary)
        C.QTimer.singleShot(0, self.owner.adapt_layouts)

    def save_all(self):
        try:
            count = save_editors(self.editors)
            self.owner.statusBar().showMessage(str(count)+' altyazı kaydedildi.', 7000)
        except Exception as error:
            from PanelWidgets import W as Panels
            Panels.QMessageBox.warning(self.owner, 'Altyazılar kaydedilemedi', str(error))
