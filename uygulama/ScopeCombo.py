"""Show a short scope title when closed without altering the selected scope."""
from PySide6 import QtWidgets as W

class ScopeCombo(W.QComboBox):
    def paintEvent(self,event):
        # Only change the painted caption; currentText/currentData stay intact
        # for the formatting commands and selection handlers.
        option=W.QStyleOptionComboBox()
        self.initStyleOption(option)
        option.currentText='Uygulama yeri'
        painter=W.QStylePainter(self)
        painter.drawComplexControl(W.QStyle.ComplexControl.CC_ComboBox,option)
        painter.drawControl(W.QStyle.ControlElement.CE_ComboBoxLabel,option)
