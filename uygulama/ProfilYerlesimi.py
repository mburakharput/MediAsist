"""Group existing naming controls without copying profile data."""
from PySide6 import QtWidgets as W
from StudioYerlesimi import disclosure

def group_options(page, layout):
    start=layout.indexOf(page.separator)-1
    stop=layout.count()-2  # Keep profile save action and trailing stretch visible.
    content=W.QVBoxLayout()
    for _ in range(stop-start):
        content.addItem(layout.takeAt(start))
    toggle,body=disclosure('Adlandırma seçenekleri',content,layout)
    layout.removeWidget(toggle);layout.removeWidget(body)
    layout.insertWidget(start,toggle);layout.insertWidget(start+1,body)
    page.naming_options_toggle=toggle
    page.naming_options_body=body
