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
        if self.orientation()!=C.Qt.Orientation.Horizontal or not getattr(self,'_configured',False):
            self.setOrientation(C.Qt.Orientation.Horizontal);self.setSizes([470,530]);self._configured=True
        height=max(280,min(440,round(self.width()*.47/2)+48))
        if self.minimumHeight()!=height:self.setMinimumHeight(height);self.setMaximumHeight(height)
        lines=self.widget(1)
        compact=self.width()<1000
        for column,width in ((0,42 if compact else 55),(1,85 if compact else 120),(2,85 if compact else 120),(4,65 if compact else 90)):lines.setColumnWidth(column,width)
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
    layout.setSpacing(6)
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
    from ReferansYerlesim import arrange_editor
    arrange_editor(page,heading,time_host)


def compact_video(panel):
    from ReferansYerlesim import arrange_video
    arrange_video(panel)
