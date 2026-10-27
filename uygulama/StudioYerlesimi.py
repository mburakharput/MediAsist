"""Responsive subtitle workbench; moving controls never replaces editor state."""
from PySide6 import QtCore as C, QtWidgets as W


class PreviewWorkspace(W.QSplitter):
    def __init__(self, video, lines):
        super().__init__(C.Qt.Orientation.Vertical)
        self.setChildrenCollapsible(False)
        self.addWidget(video)
        self.addWidget(lines)
        self.setStretchFactor(0, 1)
        self.setStretchFactor(1, 2)
        self.setMinimumWidth(0)

    def resizeEvent(self, event):
        orientation = (C.Qt.Orientation.Horizontal if self.width() >= 1050
                       else C.Qt.Orientation.Vertical)
        if self.orientation() != orientation:
            self.setOrientation(orientation)
            self.setSizes([400, 650] if orientation == C.Qt.Orientation.Horizontal else [320, 300])
        super().resizeEvent(event)


def disclosure(title, content, parent_layout):
    from PySide6.QtCore import Qt
    toggle = W.QToolButton()
    toggle.setText(title)
    toggle.setCheckable(True)
    from GorselTema import style_disclosure
    style_disclosure(toggle)
    toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    toggle.setArrowType(Qt.ArrowType.RightArrow)
    toggle.setAccessibleName(title)
    body = W.QWidget()
    body.setLayout(content)
    body.hide()
    def changed(opened):
        body.setVisible(opened)
        toggle.setArrowType(Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow)
    toggle.toggled.connect(changed)
    parent_layout.addWidget(toggle)
    parent_layout.addWidget(body)
    return toggle, body


def install(page, box, recap_layout):
    compact_video(page.video_panel)
    layout = page.editor_layout
    layout.setSpacing(8)
    layout.setAlignment(C.Qt.AlignmentFlag.AlignTop)
    page.layout().setAlignment(C.Qt.AlignmentFlag.AlignTop)
    page.secondary_tools=W.QVBoxLayout()
    analysis=layout.takeAt(0).layout()
    analysis.removeWidget(page.stats)
    for i in range(page.layout().count()):
        queue=page.layout().itemAt(i).layout()
        if queue and queue.indexOf(page.input_list)>=0:queue.addWidget(page.stats);break
    analysis.setParent(None);page.secondary_tools.addLayout(analysis)
    from ModernArayuz import ActionGrid
    for i in range(layout.count()-1,-1,-1):
        child=layout.itemAt(i).layout()
        if isinstance(child,ActionGrid):
            primary=[];secondary=[]
            for control in child.controls:
                (secondary if control.text() in ('Yazım ve onarımı aç / kapat','SRT olarak kaydet') else primary).append(control)
            child.set_controls(primary)
            page.secondary_tools.addLayout(ActionGrid(secondary))
        elif child and child.count() and child.itemAt(0).widget() and child.itemAt(0).widget().text().startswith('↑ Önüne'):
            layout.removeItem(child);child.setParent(None);page.secondary_tools.addLayout(child)
    # Reparent the existing player and table; all signals, drafts and selections survive.
    layout.removeWidget(page.lines)
    page.layout().removeWidget(page.video_panel)
    page.workbench = PreviewWorkspace(page.video_panel, page.lines)
    page.lines.setMinimumHeight(220)
    layout.insertWidget(0, page.workbench, 3)
    box.setMinimumHeight(0)
    page.preview_split.setMinimumHeight(0)
    # Keep time and text adjacent, with a clear label above the active row.
    heading = W.QLabel('Seçili satır · başlangıç, bitiş ve metin')
    heading.setObjectName('section')
    heading.setSizePolicy(W.QSizePolicy.Policy.Preferred,W.QSizePolicy.Policy.Fixed)
    layout.insertWidget(1, heading)
    timebar=layout.takeAt(2).layout();timebar.setParent(None)
    time_host=W.QWidget();time_host.setLayout(timebar);timebar.setContentsMargins(0,0,0,0)
    time_host.setFixedHeight(max(40,time_host.sizeHint().height()));layout.insertWidget(2,time_host)
    page.start.setAccessibleName('Seçili satır başlangıç zamanı')
    page.end.setAccessibleName('Seçili satır bitiş zamanı')
    page.text.setAccessibleName('Seçili altyazı metni')
    page.text.setFixedHeight(70)
    for widget in (page.ass_controls['toggle'],page.ass_controls['panel']):
        layout.removeWidget(widget);layout.addWidget(widget)
    # Secondary tools stay available without taking space from the current row.
    layout.removeItem(recap_layout)
    page.recap_toggle, page.recap_body = disclosure('Önceki bölüm araçları', recap_layout, layout)
    from GorselTema import style_disclosure
    style_disclosure(page.ass_controls['toggle'])
    page.ass_controls['toggle'].setToolTip('Yazı tipi, konum, renk ve hareket ayarlarını açın. Ayrı ASS dosyasına aktarılır.')
    page.ass_controls['toggle'].setAccessibleName('Gelişmiş altyazı efektlerini aç veya kapat')


def compact_video(panel):
    layout=panel.body.layout()
    media_bar=layout.itemAt(7).layout()
    speed_bar=layout.itemAt(8).layout()
    explanation=layout.itemAt(11).widget()
    selected=layout.itemAt(9).layout();capture=layout.itemAt(10).layout()
    cue_controls=[]
    for child in (selected,capture):
        while child.count():cue_controls.append(child.takeAt(0).widget())
        layout.removeItem(child);child.deleteLater()
    from ModernArayuz import ActionGrid
    layout.insertLayout(7,ActionGrid(cue_controls))
    layout.setSpacing(4)
    speed_bar.removeWidget(panel.speed_button)
    media_bar.addWidget(panel.speed_button)
    details=W.QVBoxLayout()
    for widget in (panel.filename,panel.technical_label,panel.embedded_tracks,panel.export_copy_button,explanation):
        layout.removeWidget(widget);details.addWidget(widget)
    while speed_bar.count():details.addItem(speed_bar.takeAt(0))
    layout.removeItem(speed_bar);speed_bar.deleteLater()
    panel.details_toggle,panel.details_body=disclosure('Video ve iz ayrıntıları',details,layout)
