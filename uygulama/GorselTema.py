"""Approved light reference palette; reuse mapped colors for dark-theme support."""
REFERENCE_STYLE = '''
QFrame#referenceFileBar { background: white; border: 1px solid #e4ebf1; border-radius: 6px; }
QFrame#referenceEditor { background: white; border: 1px solid #e4ebf1; border-radius: 6px; }
QFrame#referenceTransport { background: #192b3c; border-radius: 0; }
QLabel#transportClock { color: white; font-size: 8pt; }
QToolButton[transportControl="true"] { background: transparent; color: white; border: none; padding: 3px; }
QPushButton[referenceSidebarAction="true"] { text-align: left; border-color: transparent; }

QWidget { font-family: "Segoe UI", "Calibri"; font-size: 11pt; color: #102e49; }
QMainWindow, QWidget#workspace { background: #f5f8fb; }
QFrame#card { background: white; border: 1px solid #e4ebf1; border-radius: 9px; }
QLabel#title { color: #102e49; font-weight: 700; font-size: 18pt; }
QLabel#section { color: #102e49; font-weight: 600; font-size: 12pt; }
QPushButton { background: white; border: 1px solid #c9d8e2; border-radius: 6px; color: #102e49; }
QPushButton:hover { background: #e6f8fa; border-color: #70a9bc; }
QPushButton:pressed { background: #007f92; color: white; border-color: #007f92; }
QPushButton#primary, QPushButton#accent { background: #007f92; border: 1px solid #007f92; color: white; font-weight: 600; }
QPushButton#primary:hover, QPushButton#accent:hover { background: #006b7b; border-color: #006b7b; color: white; }
QPushButton#primary:pressed, QPushButton#accent:pressed { background: #006b7b; border-color: #006b7b; color: white; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#accent:disabled { background: #f0f5f8; color: #7c8d9e; border-color: #e0e8ee; }
QPushButton#nav { font-size: 12pt; background: white; color: #102e49; border: 1px solid transparent; border-radius: 6px; padding: 14px 16px; }
QPushButton#nav:hover { background: #e6f8fa; border-color: #b6dfe5; }
QPushButton#nav:checked { background: #007f92; color: white; border: 1px solid #007f92; padding: 14px 16px; font-weight: 600; }
QPushButton#nav:checked:hover { background: #006b7b; border-color: #006b7b; color: white; }
QPushButton#sidebar_action { background: white; color: #102e49; border: 1px solid #c9d8e2; border-radius: 6px; }
QPushButton#sidebar_action:hover { background: #e6f8fa; border-color: #70a9bc; }
QPushButton#sidebar_action:checked { background: #007f92; color: white; border-color: #007f92; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: white; color: #102e49; border-color: #c9d8e2; border-radius: 6px; }
QTextEdit, QPlainTextEdit { background: white; color: #102e49; border-color: #c9d8e2; border-radius: 6px; }
QTableWidget { selection-background-color: #bcecf1; selection-color: #102e49; }
QTableWidget::item:selected { background: #bcecf1; color: #102e49; }
QHeaderView::section { background: #f8fafc; color: #102e49; font-weight: 600; }
QTabBar::tab { background: transparent; color: #102e49; border-radius: 0; }
QTabBar::tab:selected { background: transparent; color: #102e49; border-bottom: 3px solid #007f92; font-weight: 600; }
QToolButton { background: white; color: #102e49; border: 1px solid #c9d8e2; border-radius: 5px; padding: 5px 8px; }
QToolButton:hover { background: #e6f8fa; border-color: #70a9bc; }
QToolButton[referenceDisclosure="true"] { text-align: left; border-color: #e4ebf1; padding: 4px 10px; font-weight: 600; }
'''


def style_disclosure(control):
    from PySide6 import QtCore as C, QtWidgets as W
    control.setProperty('referenceDisclosure', True)
    control.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
    control.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    control.setArrowType(C.Qt.ArrowType.DownArrow if control.isChecked() else C.Qt.ArrowType.RightArrow)
    control.toggled.connect(lambda opened: control.setArrowType(C.Qt.ArrowType.DownArrow if opened else C.Qt.ArrowType.RightArrow))
