"""Sezon raporu için salt okunur, filtrelenebilir sonuç penceresi."""
from pathlib import Path
from PySide6 import QtCore as C
from PanelWidgets import W
from SezonAltyaziDenetimi import report_csv, report_json
from SezonDenetimModel import SeasonTableModel, SeasonTableView


class SezonDenetimPaneli(W.QDialog):
    def __init__(self, owner, report):
        super().__init__(owner)
        self.owner = owner
        self.report = report
        self.setWindowTitle('Sezonluk altyazı denetimi — salt okunur')
        self.resize(1040, 670)
        self.setMinimumSize(650, 440)
        outer = W.QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        self.summary = W.QLabel()
        self.summary.setWordWrap(True)
        outer.addWidget(self.summary)
        filters = W.QHBoxLayout()
        self.filter = W.QComboBox()
        self.filter.addItems(['Tüm bölümler', 'İnceleme gerekenler', 'Eksik çeviri adayları',
                              'Kalite uyarıları', 'Dosya/kurgu belirsizliği',
                              'Kimliği belirsiz dosyalar'])
        self.filter.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.filter, 1)
        self.open_button = W.QPushButton('Seçili Türkçe SRT’yi Stüdyo’da aç')
        self.open_button.clicked.connect(self.open_selected)
        filters.addWidget(self.open_button)
        outer.addLayout(filters)
        self.model=SeasonTableModel(self)
        self.table = SeasonTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(0, W.QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(160)
        self.table.selectionModel().selectionChanged.connect(self.show_details)
        outer.addWidget(self.table, 3)
        self.details = W.QPlainTextEdit()
        self.details.setReadOnly(True)
        outer.addWidget(self.details, 2)
        actions = W.QHBoxLayout()
        export_csv = W.QPushButton('CSV raporu kaydet')
        export_csv.clicked.connect(lambda: self.export('csv'))
        export_json = W.QPushButton('JSON raporu kaydet')
        export_json.clicked.connect(lambda: self.export('json'))
        close = W.QPushButton('Kapat')
        close.clicked.connect(self.close)
        for control in (export_csv, export_json, close):
            actions.addWidget(control)
        outer.addLayout(actions)
        summary = report['summary']
        partial = ' · DURDURULDU: KISMİ RAPOR' if report['cancelled'] else ''
        self.summary.setText(f"{summary['episodes']} bölüm · {summary['videos']} video · "
                             f"{summary['tr_subtitles']} Türkçe SRT · "
                             f"{summary['quality_issues']} kalite uyarısı · "
                             f"{summary['translation_candidates']} olası eksik çeviri · "
                             f"{summary['unmatched_files']} kimliği belirsiz dosya{partial}\n"
                             'Eşleşmeler zaman/isim temellidir; kaynak dosyalar değiştirilmez.')
        self.visible_rows = []
        self.refresh()

    def refresh(self, *_):
        index = self.filter.currentIndex()
        if index == 5:
            self.visible_rows=[{'episode':Path(item['file']).name,'status':'unmatched','videos':[],'tr':[],'source':[],'quality':[],'missing_candidates':[],'notes':[],'issue':item} for item in self.report.get('issues',[])]
        else:
            self.visible_rows = [row for row in self.report['episodes']
                                 if index == 0 or
                                 (index == 1 and row['status'] != 'uyarı_yok') or
                                 (index == 2 and row['missing_candidates']) or
                                 (index == 3 and row['quality']) or
                                 (index == 4 and row['notes'])]
        self.model.set_rows(self.visible_rows)
        if self.visible_rows:
            self.table.selectRow(0)
        else:
            extra = '\n'.join('KİMLİĞİ BELİRSİZ: ' + item['file'] for item in self.report['issues'])
            self.details.setPlainText('Bu filtrede bölüm yok.' + ('\n' + extra if extra else ''))

    def show_details(self):
        index = self.table.currentIndex().row()
        if not (0 <= index < len(self.visible_rows)):
            self.details.clear()
            return
        row = self.visible_rows[index]
        if row.get('issue'):
            issue=row['issue']
            self.details.setPlainText('Kimliği belirsiz dosya: '+issue.get('file','')+'\nNeden: '+issue.get('detail',''))
            self.open_button.setEnabled(False)
            return
        self.open_button.setEnabled(len(row['tr'])==1)
        lines = [row['episode'], 'Video: ' + (', '.join(row['videos']) or 'Yok'),
                 'Türkçe: ' + (', '.join(row['tr']) or 'Yok'),
                 'Kaynak: ' + (', '.join(row['source']) or 'Yok')]
        lines.extend('UYARI: ' + text for text in row['notes'])
        lines.extend(f"KALİTE: {x['type']} · {x['severity']} · "
                     f"{x['start_ms']}–{x['end_ms']} ms" for x in row['quality'])
        lines.extend(f"İNCELEME ADAYI: {x['tur']} · {x['baslangic_ms']}–{x['bitis_ms']} ms"
                     for x in row['missing_candidates'])
        self.details.setPlainText('\n'.join(lines))

    def open_selected(self):
        index = self.table.currentIndex().row()
        if not 0 <= index < len(self.visible_rows):
            return
        if self.visible_rows[index].get('issue'):
            return
        paths = self.visible_rows[index]['tr']
        if len(paths) != 1:
            W.QMessageBox.information(self, 'Belirsiz seçim',
                'Açmak için tam bir Türkçe SRT bulunmalı; birden fazla aday varsa elle seçin.')
            return
        path = Path(paths[0])
        if path.is_symlink() or not path.is_file():
            W.QMessageBox.warning(self, 'Dosya değişti', 'SRT yeniden seçilmeli.')
            return
        workspace = self.owner.studio_workspace
        editor = workspace.active
        if editor.is_dirty() and not self.owner.confirm('Kaydedilmemiş değişiklikler',
                'Açık editörde kaydedilmemiş değişiklikler var. Yeni dosya açılsın mı?'):
            return
        try:
            editor.load_path(path)
            self.owner.navigate('Altyazı Stüdyosu')
            self.owner.studio_tabs.setCurrentWidget(workspace)
            self.close()
        except Exception as exc:
            W.QMessageBox.warning(self, 'SRT açılamadı', str(exc))

    def export(self, format_name):
        suffix = '.json' if format_name == 'json' else '.csv'
        selected, _ = W.QFileDialog.getSaveFileName(self, 'Salt okunur sezon raporunu dışa aktar',
                        str(Path.home() / ('MediAsist-Sezon-Raporu' + suffix)),
                        'JSON (*.json)' if format_name == 'json' else 'CSV (*.csv)')
        if not selected:
            return
        target = Path(selected)
        if target.suffix.lower() != suffix:
            target = target.with_suffix(suffix)
        # Exclusive creation: a report never overwrites an existing user file.
        try:
            from GuvenliDosya import exclusive_write
            data = report_json(self.report) if format_name == 'json' else report_csv(self.report)
            exclusive_write(target, ('\ufeff' + data).encode('utf-8') if format_name == 'csv'
                            else data.encode('utf-8'))
        except FileExistsError:
            W.QMessageBox.warning(self, 'Dosya mevcut', 'Mevcut dosyanın üzerine yazılmadı. Farklı ad seçin.')
        except (OSError, ValueError) as exc:
            W.QMessageBox.warning(self, 'Dışa aktarma başarısız', str(exc))
