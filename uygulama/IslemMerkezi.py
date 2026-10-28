"""Session-only operation status panel."""
from PySide6 import QtWidgets as W
class OperationCenter(W.QWidget):
    def __init__(self,owner):
        super().__init__()
        self.entries=[]
        outer=W.QVBoxLayout(self)
        title=W.QLabel('İşlem Merkezi')
        title.setObjectName('title')
        outer.addWidget(title)
        self.status=W.QLabel('Devam eden işlem yok.')
        outer.addWidget(self.status)
        self.table=W.QTableWidget(0,2)
        self.table.setHorizontalHeaderLabels(['Durum','Açıklama'])
        self.table.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        outer.addWidget(self.table)
    def record(self,state,message):
        message=str(message or '')[:300]
        self.table.insertRow(0)
        self.table.setItem(0,0,W.QTableWidgetItem(state))
        self.table.setItem(0,1,W.QTableWidgetItem(message))
        while self.table.rowCount()>500:self.table.removeRow(self.table.rowCount()-1)
        self.status.setText(message if state=='Sürüyor' else 'Devam eden işlem yok.')
