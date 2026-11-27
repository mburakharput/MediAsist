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
        # Two compact toolbar rows prevent controls from forcing excessive width.
        header = W.QGridLayout()
        header.setHorizontalSpacing(8)
        header.setVerticalSpacing(6)
        from ModernArayuz import label, button
        self.header_grid = header
        self.header_title = label('Altyazı Stüdyosu', 'title')
        header.addWidget(self.header_title, 0, 0, 1, 3)
        self.dual_toggle = button('Yan yana düzenle', lambda: None)
        self.dual_toggle.setCheckable(True)
        self.dual_toggle.setEnabled(False)
        self.dual_toggle.setToolTip('İki farklı altyazıyı bağımsız sütunlarda açın.')
        self.dual_toggle.toggled.connect(self.toggle_dual)
        header.addWidget(self.dual_toggle, 0, 3)
        self.compare_button = button('Karşılaştır', self.toggle_compare)
        self.compare_button.setToolTip('İki açık altyazıyı salt okunur olarak karşılaştırır.')
        self.compare_button.setVisible(False)
        header.addWidget(self.compare_button, 1, 0)
        self.speech_button = button('Konuşma boşlukları', self.toggle_speech)
        self.speech_button.setToolTip('Seçili kayıtlı SRT için video sesindeki altyazısız konuşma adaylarını incele.')
        self.speech_button.setVisible(False)
        header.addWidget(self.speech_button, 1, 1)
        self.review_summary_button = button('İnceleme özeti', self.toggle_review_summary)
        self.review_summary_button.setToolTip('Karşılaştırma, konuşma ve mevcut kalite uyarılarını ortak salt okunur listede gösterir.')
        self.review_summary_button.setVisible(False)
        header.addWidget(self.review_summary_button, 1, 2)
        self.save_all_button = button('İkisini kaydet', self.save_all, 'primary')
        self.save_all_button.setToolTip('İki sütunu denetler; kaydetme hatasında tamamlanan yazmaları geri almaya çalışır.')
        header.addWidget(self.save_all_button, 1, 3)
        self.save_all_button.hide()
        for col in range(4):
            header.setColumnStretch(col, 1)
        layout.addLayout(header)
        self.columns = W.QSplitter(C.Qt.Orientation.Horizontal)
        self.columns.setChildrenCollapsible(False)
        self.columns.setMinimumWidth(0)
        self.columns.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Expanding)
        self.primary_host, self.primary_scroll = self.make_column(primary, review)
        layout.addWidget(self.columns, 1)
        self.compare_panel = None
        self.speech_panel = None
        self.review_summary_panel = None
        app = W.QApplication.instance()
        app.focusChanged.connect(self.focus_changed)
        self._header_compact = False
        C.QTimer.singleShot(0, self.adapt_columns)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adapt_columns()

    def adapt_columns(self):
        """Wide screens show two columns; narrow screens stack them."""
        if not hasattr(self, 'columns'):
            return
        narrow = self.width() < 1100
        self.adapt_header()
        orientation = (C.Qt.Orientation.Vertical if narrow
                       else C.Qt.Orientation.Horizontal)
        if self.columns.orientation() != orientation:
            self.columns.setOrientation(orientation)
            if self.secondary and self.dual_toggle.isChecked():
                self.columns.setSizes([1, 1])

    def adapt_header(self):
        """Reflow original controls; never recreate buttons or their signals."""
        compact = self.width() < 760
        if getattr(self, '_header_compact', None) == compact:
            return
        self._header_compact = compact
        grid = self.header_grid
        controls = (self.header_title, self.dual_toggle, self.compare_button,
                    self.speech_button, self.review_summary_button, self.save_all_button)
        for widget in controls:
            grid.removeWidget(widget)
        if compact:
            # Two columns keep review actions accessible in 800-pixel windows.
            grid.addWidget(self.header_title, 0, 0, 1, 2)
            grid.addWidget(self.dual_toggle, 1, 0, 1, 2)
            grid.addWidget(self.compare_button, 2, 0)
            grid.addWidget(self.speech_button, 2, 1)
            grid.addWidget(self.review_summary_button, 3, 0)
            grid.addWidget(self.save_all_button, 3, 1)
        else:
            grid.addWidget(self.header_title, 0, 0, 1, 3)
            grid.addWidget(self.dual_toggle, 0, 3)
            grid.addWidget(self.compare_button, 1, 0)
            grid.addWidget(self.speech_button, 1, 1)
            grid.addWidget(self.review_summary_button, 1, 2)
            grid.addWidget(self.save_all_button, 1, 3)
        for col in range(4):
            grid.setColumnStretch(col, 1 if col < (2 if compact else 4) else 0)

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
                if self.active is not page:
                    self.active = page
                    self.speech_button.setVisible(bool(page.path and Path(page.path).suffix.lower() == '.srt'))
                    self.review_summary_button.setVisible(bool(page.path and Path(page.path).suffix.lower() == '.srt'))
                    if self.review_summary_panel is not None:
                        self.review_summary_panel.invalidate()
                    if self.speech_panel is not None and not self.speech_panel.running:
                        self.speech_panel.hide()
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
        available = bool(self.secondary and self.dual_toggle.isChecked() and not self.secondary_scroll.isHidden() and self.primary.path and self.secondary.path)
        self.compare_button.setVisible(available)
        self.speech_button.setVisible(bool(self.active.path and Path(self.active.path).suffix.lower() == '.srt'))
        self.review_summary_button.setVisible(bool(self.active.path and Path(self.active.path).suffix.lower() == '.srt'))
        if self.review_summary_panel is not None:
            self.review_summary_panel.invalidate()
        if self.speech_panel is not None and not self.speech_panel.running:
            self.speech_panel.hide()
        if self.compare_panel is not None:
            self.compare_panel.invalidate()
            if not available:
                self.compare_panel.hide()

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
        if not enabled and self.review_summary_panel is not None:
            self.review_summary_panel.invalidate()
        if not enabled and self.compare_panel is not None:
            self.compare_panel.hide()
        if enabled:
            self.adapt_columns()
            self.columns.setSizes([1, 1])
        self.editor_loaded(self.secondary if self.secondary else self.primary)
        C.QTimer.singleShot(0, self.owner.adapt_layouts)

    def toggle_compare(self):
        if self.compare_panel is not None and self.compare_panel.isVisible():
            self.compare_panel.hide()
            return
        if not self.secondary or not self.primary.path or not self.secondary.path:
            return
        if self.compare_panel is None:
            from AltyaziKarsilastirmaPaneli import KarsilastirmaPaneli
            self.compare_panel = KarsilastirmaPaneli(self.primary, self.secondary, self)
            self.layout().addWidget(self.compare_panel)
            self.compare_panel.setMaximumHeight(310)
        self.compare_panel.show()
        self.compare_panel.refresh()

    def toggle_speech(self):
        if self.speech_panel is not None and self.speech_panel.isVisible():
            self.speech_panel.hide()
            return
        page = self.active
        if not page.path or Path(page.path).suffix.lower() != '.srt':
            return
        if self.speech_panel is None:
            from KonusmaBoslukPaneli import KonusmaBoslukPaneli
            self.speech_panel = KonusmaBoslukPaneli(self, self)
            self.layout().addWidget(self.speech_panel)
            self.speech_panel.setMaximumHeight(320)
        if not self.speech_panel.running:
            self.speech_panel.set_page(page)
        self.speech_panel.show()

    def toggle_review_summary(self):
        if self.review_summary_panel is not None and self.review_summary_panel.isVisible():
            self.review_summary_panel.hide()
            return
        if self.review_summary_panel is None:
            from OrtakIncelemePaneli import OrtakIncelemePaneli
            self.review_summary_panel = OrtakIncelemePaneli(self, self)
            self.layout().addWidget(self.review_summary_panel)
            self.review_summary_panel.setMaximumHeight(320)
        self.review_summary_panel.show()
        self.review_summary_panel.refresh()

    def save_all(self):
        try:
            count = save_editors(self.editors)
            self.owner.statusBar().showMessage(str(count)+' altyazı kaydedildi.', 7000)
        except Exception as error:
            from PanelWidgets import W as Panels
            Panels.QMessageBox.warning(self.owner, 'Altyazılar kaydedilemedi', str(error))
