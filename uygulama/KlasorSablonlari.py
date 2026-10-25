"""Human-readable folder choices with an optional advanced template editor."""
from PanelWidgets import W

OPTIONS={
 'root_template':[('Dizi adı ve dizinin yayın yılları','{title} ({series_years})'),('Yalnız dizi adı','{title}'),('Dizi adı ve ilk yayın yılı','{title} ({start_year})')],
 'season_template':[('Dizi adı, sezon ve sezonun yayın yılları','{title} {season} ({season_years})'),('Sezon 01 biçimi','Sezon {season_number}'),('Season 01 biçimi','Season {season_number}'),('S01 biçimi','{season}')],
 'special_template':[('Normal sezon düzenini kullan',''),('Özel bölümler','Özel bölümler'),('Dizi adı ve Özel bölümler','{title} - Özel bölümler')]
}
DEFAULTS={'root_template':'{title} ({series_years})','season_template':'{title} {season} ({season_years})','special_template':''}
LABELS={'root_template':'Dizinin ana klasörü','season_template':'Her sezonun klasörü','special_template':'Özel bölümler (S00)'}

def template_controls(layout,values):
    note=W.QLabel('Klasör adlarının nasıl görüneceğini seçin. Her sezon kendi yayın yıllarını kullanır. Özel bölümler, sezon numarası 0 olan bölümlerdir.')
    note.setWordWrap(True);layout.addWidget(note)
    controls={};selectors={}
    for key,options in OPTIONS.items():
        layout.addWidget(W.QLabel(LABELS[key]))
        selector=W.QComboBox()
        for title,template in options:selector.addItem(title,template)
        selector.addItem('Kendi düzenim (gelişmiş)',None)
        value=values.get(key,DEFAULTS[key]);current=next((i for i,(_,t) in enumerate(options) if t==value),len(options))
        selector.setCurrentIndex(current);layout.addWidget(selector);selectors[key]=selector
        controls[key]=W.QLineEdit(value);controls[key].setObjectName(key)
    preview=W.QLabel();preview.setWordWrap(True);preview.setObjectName('preview');preview.setMinimumHeight(100);layout.addWidget(preview)
    advanced=W.QCheckBox('Gelişmiş şablonları düzenle');layout.addWidget(advanced)
    details=W.QWidget();details_layout=W.QFormLayout(details)
    for key,control in controls.items():details_layout.addRow(LABELS[key],control)
    help_text=W.QLabel('Alanlar: {title} = dizi adı · {season} = S01 · {season_number} = 01\n{series_years} = dizinin yayın yılları · {season_years} = yalnız o sezonun yayın yılları\n{start_year} / {end_year} = dizinin ilk / son yılı · {season_first} / {season_last} = sezonun ilk / son yılı')
    help_text.setWordWrap(True);details_layout.addRow(help_text);layout.addWidget(details)
    def refresh(*args):
        from Profiller import render_folder
        data=dict(title='Örnek Dizi',year='2018',start_year='2018',end_year='2023',series_years='2018–2023',season='S01',season_number='01',season_first='2018',season_last='2019',season_years='2018–2019')
        try:
            root=render_folder(controls['root_template'].text(),data)
            season=render_folder(controls['season_template'].text(),data)
            special_data=dict(data,season='S00',season_number='00')
            special=render_folder(controls['special_template'].text() or controls['season_template'].text(),special_data)
            preview.setText('Örnek klasör ağacı (temsili tarihler):\n'+(root or 'Ana klasör yok')+'\n    '+(season or 'Sezon klasörü yok')+'\n    '+(special or 'Özel bölüm klasörü yok'))
        except ValueError as exc:preview.setText('Örnek oluşturulamadı: '+str(exc))
    def choose(key):
        value=selectors[key].currentData()
        if value is not None:controls[key].setText(value)
        else:advanced.setChecked(True)
        refresh()
    for key,selector in selectors.items():
        selector.currentIndexChanged.connect(lambda _,k=key:choose(k))
        controls[key].textChanged.connect(refresh)
    advanced.toggled.connect(details.setVisible)
    advanced.setChecked(any(s.currentData() is None for s in selectors.values()))
    details.setVisible(advanced.isChecked());refresh()
    return controls
