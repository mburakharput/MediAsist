"""Lightweight Qt model for large, read-only season audit results."""
from PySide6 import QtCore as C, QtWidgets as W


class SeasonTableModel(C.QAbstractTableModel):
    HEADERS=('Bölüm','Durum','Türkçe SRT','Kaynak SRT','Kalite uyarısı','Eksik çeviri adayı')

    def __init__(self,parent=None):
        super().__init__(parent);self.rows=[]

    def rowCount(self,parent=C.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self,parent=C.QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def set_rows(self,rows):
        self.beginResetModel();self.rows=list(rows);self.endResetModel()

    def data(self,index,role=C.Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0<=index.row()<len(self.rows)):
            return None
        row=self.rows[index.row()]
        issue=row.get('issue')
        values=(row['episode'],'Eşleşmeyen dosya' if issue else
                ('İnceleme gerekli' if row['status']!='uyarı_yok' else 'Uyarı yok'),
                str(len(row['tr'])),str(len(row['source'])),str(len(row['quality'])),
                str(len(row['missing_candidates'])))
        if role==C.Qt.ItemDataRole.DisplayRole:return values[index.column()]
        if role==C.Qt.ItemDataRole.ToolTipRole:
            return issue.get('file','') if issue else values[index.column()]
        return None

    def headerData(self,section,orientation,role=C.Qt.ItemDataRole.DisplayRole):
        if role==C.Qt.ItemDataRole.DisplayRole and orientation==C.Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None


class SeasonTableView(W.QTableView):
    """Compatibility row count for the existing dialog contract and tests."""
    def rowCount(self):
        model=self.model()
        return model.rowCount() if model is not None else 0
