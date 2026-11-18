"""Small consistent outline symbols for the reference desktop layout."""
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W,QtSvg
PATHS={
'archive':'<path d="M3 7h6l2-2h9a1 1 0 0 1 1 1v13H3z"/><path d="M3 9h18"/>',
'naming':'<path d="M3 13 13 3h7v7L10 20z"/><circle cx="16.5" cy="6.5" r="1"/>',
'studio':'<rect x="3" y="4" width="18" height="15" rx="2"/><path d="M6 13h5m2 0h5M6 16h9"/>',
'mkv':'<rect x="4" y="3" width="16" height="18" rx="1"/><path d="M8 3v18M16 3v18M4 8h4m8 0h4M4 16h4m8 0h4"/>',
'operation':'<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 9h8M8 13h8M8 17h5"/>',
'recovery':'<path d="M4 10a8 8 0 1 1 1 8M4 4v6h6"/><path d="M12 7v5l3 2"/>',
'settings':'<circle cx="12" cy="12" r="3"/><path d="m9 3 1 2h4l1-2 3 2-1 2 2 3 2 1v3l-2 1-2 3 1 2-3 1-1-2h-4l-1 2-3-1 1-2-2-3-2-1v-3l2-1 2-3-1-2z"/>',
'components':'<path d="M4 4h6V2a2 2 0 0 1 4 0v2h6v6h2a2 2 0 0 1 0 4h-2v6h-6v-2a2 2 0 0 0-4 0v2H4v-6H2a2 2 0 0 1 0-4h2z"/>',
'update':'<path d="M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4"/>',
'save':'<path d="M4 3h13l3 3v15H4zM8 3v6h8V3M8 21v-8h8v8"/>',
'check':'<path d="m4 12 5 5L20 6"/>',
'undo':'<path d="m8 4-5 5 5 5M3 9h10a6 6 0 0 1 0 12h-2"/>',
'redo':'<path d="m16 4 5 5-5 5M21 9H11a6 6 0 0 0 0 12h2"/>',
'add':'<path d="M5 3h10l4 4v14H5zM14 3v5h5M9 14h6m-3-3v6"/>',
'close':'<path d="m5 5 14 14M19 5 5 19"/>',
'video':'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m10 8 6 4-6 4z"/>',
}

def icon(name,color=None):
    if color is None:
        app=W.QApplication.instance()
        theme=app.property('mediasist_theme')
        dark=theme=='Koyu' if theme in ('Koyu','Açık') else app.palette().color(G.QPalette.ColorRole.Window).lightness()<128
        color='#dbe6f0' if dark else '#102e49'
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"><g fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</g></svg>'
    pix=G.QPixmap(48,48);pix.setDevicePixelRatio(2);pix.fill(C.Qt.GlobalColor.transparent)
    painter=G.QPainter(pix);QtSvg.QSvgRenderer(C.QByteArray(svg.encode())).render(painter,C.QRectF(0,0,24,24));painter.end()
    return G.QIcon(pix)
