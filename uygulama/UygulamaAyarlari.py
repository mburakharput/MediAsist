"""Portable preferences, application-wide theme and compact window sizing."""
import json,os,re
from pathlib import Path
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W
from PanelWidgets import W
from Yollar import ANA_KLASOR,KAYNAK_KLASORU
SETTINGS_FILE=ANA_KLASOR/'Ayarlar'/'uygulama.json'
DEFAULTS=dict(theme='Açık',window='Kompakt',start_page='İsimlendirme',recursive=True,poster_auto=False,subtitle_tags=True,mkv_log=False,mkv_backup=False,ui_font_size='Normal',subtitle_preview_size='Normal',subtitle_preview_contrast=True,archive_root='',last_width=1180,last_height=760,last_maximized=False)
PAGES=['İsimlendirme','Arşiv Düzenleyici','Altyazı Stüdyosu','MKV Merkezi','İşlem Merkezi','Kurtarma Merkezi']

def clean(values):
    result=dict(DEFAULTS)
    if not isinstance(values,dict):return result
    for k,choices in [('theme',['Açık','Koyu']),('window',['Kompakt','Geniş','Son boyutu hatırla']),('start_page',PAGES)]:
        if values.get(k) in choices:result[k]=values[k]
    for key,choices in [('ui_font_size',['Küçük','Normal','Büyük']),('subtitle_preview_size',['Normal','Büyük','Çok büyük'])]:
        if values.get(key) in choices:result[key]=values[key]
    for k in ['recursive','poster_auto','subtitle_tags','mkv_log','mkv_backup','subtitle_preview_contrast','last_maximized']:
        if isinstance(values.get(k),bool):result[k]=values[k]
    if isinstance(values.get('archive_root'),str):result['archive_root']=values['archive_root'][:2048]
    for k,low,high in [('last_width',960,4000),('last_height',620,2500)]:
        if isinstance(values.get(k),int) and not isinstance(values[k],bool):result[k]=min(high,max(low,values[k]))
    return result

def load(path=None):
    try:return clean(json.loads(Path(path or SETTINGS_FILE).read_text(encoding='utf8')))
    except (OSError,ValueError,TypeError):return dict(DEFAULTS)

def save(values,path=None):
    from GuvenliDosya import atomic_write
    atomic_write(Path(path or SETTINGS_FILE),json.dumps(clean(values),ensure_ascii=False,indent=2).encode('utf8'))

COLORS={'#647b8c':'#a3b4c5','#315e70':'#315e70','#3f7485':'#4b8293','#8bcaca':'#79b9bc','#5c9c9f':'#70b5ba','#4a858a':'#5e9fa6','#17324d':'#dbe6f0','#f5f8fb':'#0c1623','#e4ebf1':'#2b3d50','#edfafa':'#16343e','#c9eeee':'#28535b','#102e49':'#e3eff8','#7c8d9e':'#a3b4c5','#009eae':'#43d0da','#e0e8ee':'#2d4358','#4d677d':'#c0d0df','#eef8fa':'#1c3547','#b6dfe5':'#3a6e7d','#daeff3':'#254758','#657c90':'#b3c3d3','#e6f8fa':'#123c47','#0098ab':'#54d4df','#f0f7fa':'#1c3042','#dde6ed':'#304559','#bcecf1':'#245563','#c9d8e2':'#426073','#e5edf2':'#2b3e52','#12465d':'#c3ecf0','#b9e7ec':'#39717b','#f5fafc':'#1b3043','#e9f7fa':'#183e4d','#edf2f6':'#243749','#f8fafc':'#17283a','#7b8d9e':'#acbecf','#e6edf2':'#2b3d50','#f0f5f8':'#102132','#a8c5d2':'#496879','#70a9bc':'#6999ad','#e4edf2':'#2b4054','#7d8e9d':'#a6b8c9','#edf3f7':'#192b3c','#6b8195':'#a6bccf','#e0f6f8':'#16414b','#008fa5':'#63d7e2','#e0e9ef':'#2b4054','#176278':'#7cdae5'}
def dark_style(style):
    style=re.sub(r'#[0-9a-fA-F]{6}',lambda m:COLORS.get(m[0].lower(),m[0]),style)
    return re.sub(r'background:\s*white', 'background: #142437',style)

def apply_theme(theme):
    from ModernArayuz import STYLE
    app=W.QApplication.instance()
    if app is None:return
    if app.property('mediasist_theme')==theme and app.styleSheet():return
    palette=app.style().standardPalette()
    if theme=='Koyu':
        for role,value in [('Window','#0c1623'),('WindowText','#dbe6f0'),('Base','#142437'),('AlternateBase','#192b3c'),('Text','#dbe6f0'),('Button','#142437'),('ButtonText','#dbe6f0'),('Highlight','#245563'),('HighlightedText','#e8f9fc'),('ToolTipBase','#142437'),('ToolTipText','#e8f9fc'),('PlaceholderText','#8c9fb0')]:palette.setColor(getattr(G.QPalette.ColorRole,role),G.QColor(value))
        palette.setColor(G.QPalette.ColorGroup.Disabled,G.QPalette.ColorRole.Text,G.QColor('#65798a'))
    app.setPalette(palette)
    style=dark_style(STYLE) if theme=='Koyu' else STYLE
    factor={'Küçük':0.9,'Normal':1.0,'Büyük':1.2}.get(app.property('ui_font_size'),1.0)
    style=re.sub(r'(font-size:\s*)(\d+(?:\.\d+)?)(px|pt)',lambda m:m[1]+str(round(float(m[2])*factor))+m[3],style)
    style=style.replace('CHECK_ICON',(KAYNAK_KLASORU/'tasarim/check.svg').as_posix()).replace('DOWN_ICON',(KAYNAK_KLASORU/'tasarim/down.svg').as_posix())
    tooltip='QToolTip { background: #203444; color: #dceaf3; border: 1px solid #476174; padding: 5px 8px; }' if theme=='Koyu' else 'QToolTip { background: #f0f7fa; color: #29485e; border: 1px solid #cfdee7; padding: 5px 8px; }'
    app.setStyleSheet(style+'\n'+tooltip+'\nQLabel#previewName {color: '+('#7cdae5' if theme=='Koyu' else '#176278')+';font-size:11pt;font-weight:600;}')
    app.setProperty('mediasist_theme',theme)

def startup_size(settings,area):
    width,height=(1360,860) if settings['window']=='Geniş' else (1180,760)
    if settings['window']=='Son boyutu hatırla':width,height=settings['last_width'],settings['last_height']
    return min(width,area.width()),min(height,max(400,area.height()-32))

def apply_preferences(window,values):
    window.preferences=clean(values)
    app=W.QApplication.instance()
    if app is not None:
        point={'Küçük':9,'Normal':10,'Büyük':12}[window.preferences['ui_font_size']]
        font=G.QFont(app.font());font.setPointSize(point);app.setFont(font)
        app.setProperty('ui_font_size',window.preferences['ui_font_size'])
        app.setProperty('subtitle_preview_size',window.preferences['subtitle_preview_size'])
        app.setProperty('subtitle_preview_contrast',window.preferences['subtitle_preview_contrast'])
        app.setProperty('mediasist_theme',None)
    window.media_recursive=window.preferences['recursive'];window.archive.poster_auto.setChecked(window.preferences['poster_auto']);window.pairing.tags.setChecked(window.preferences['subtitle_tags']);apply_theme(window.preferences['theme'])
    if hasattr(window,'version_label'):
        text=window.version_label.text()
        text=re.sub(r'<a(?: style="[^"]*")? ', '<a style="color:'+('#7cdae5' if window.preferences['theme']=='Koyu' else '#176278')+'" ',text)
        window.version_label.setText(text)
    if hasattr(window,'studio_workspace'):
        for page in window.studio_workspace.editors:
            if page.video_panel is not None:page.video_panel.surface.update()
        window.adapt_layouts()
    if getattr(window,'current_menu',None)=='Arşiv Düzenleyici':C.QTimer.singleShot(0,window.archive.auto_analyze_saved_root)

def show_settings(owner):
    from ModernArayuz import label,button,card
    dialog=W.QWidget();dialog.setObjectName('workspace')
    outer=W.QVBoxLayout(dialog);outer.setContentsMargins(22,22,22,22);outer.addWidget(label('Ayarlar','title'))
    scroll=W.QScrollArea();scroll.setWidgetResizable(True);body=W.QWidget();body.setObjectName('workspace');layout=W.QVBoxLayout(body);layout.setContentsMargins(0,0,8,0);scroll.setWidget(body);outer.addWidget(scroll,1)
    values=owner.preferences;controls={}
    f,fl=card();fl.addWidget(label('Görünüm ve açılış','section'));form=W.QFormLayout();form.setRowWrapPolicy(W.QFormLayout.RowWrapPolicy.WrapLongRows)
    for key,title,choices in [('theme','Arayüz teması',['Açık','Koyu']),('window','Açılış pencere boyutu',['Kompakt','Geniş','Son boyutu hatırla']),('start_page','Açılış menüsü',PAGES)]:
        control=W.QComboBox();control.addItems(choices);control.setCurrentText(values[key]);controls[key]=control;form.addRow(title,control)
    font_box=W.QComboBox();font_box.addItems(['Küçük','Normal','Büyük']);font_box.setCurrentText(values.get('ui_font_size','Normal'));controls['ui_font_size']=font_box;form.addRow('Yazı boyutu',font_box)
    fl.addLayout(form);layout.addWidget(f)
    f,fl=card();fl.addWidget(label('Altyazı önizleme','section'))
    preview_size=W.QComboBox();preview_size.addItems(['Normal','Büyük','Çok büyük']);preview_size.setCurrentText(values.get('subtitle_preview_size','Normal'));controls['subtitle_preview_size']=preview_size
    subtitle_form=W.QFormLayout();subtitle_form.addRow('Video üzerindeki altyazı',preview_size);fl.addLayout(subtitle_form)
    contrast=W.QCheckBox('Okunabilirlik için koyu kontur kullan');contrast.setChecked(values.get('subtitle_preview_contrast',True));controls['subtitle_preview_contrast']=contrast;fl.addWidget(contrast)
    fl.addWidget(label('Yalnız önizlemeyi etkiler; SRT/ASS dosyalarını değiştirmez.','muted',True));layout.addWidget(f)
    f,fl=card();fl.addWidget(label('Dosyalar ve posterler','section'))
    archive_root=W.QLineEdit(values.get('archive_root',''));archive_root.setReadOnly(True);archive_root.setPlaceholderText('Arşiv kökü seçilmedi')
    def choose_archive_root():
        selected=W.QFileDialog.getExistingDirectory(dialog,'Arşiv klasörü',archive_root.text() or str(Path.home()))
        if selected:archive_root.setText(selected)
    rootrow=W.QHBoxLayout();rootrow.addWidget(archive_root,1);rootrow.addWidget(button('Arşiv seç',choose_archive_root));fl.addWidget(label('Otomatik analiz edilecek arşiv kökü','muted'));fl.addLayout(rootrow)
    for key,text in [('recursive','Klasör eklerken alt klasörlerdeki videoları da tara'),('poster_auto','Arşive ekleyince TMDB poster aramasını aç'),('subtitle_tags','Eşleştirmede dil / forced / SDH etiketlerini koru')]:
        control=W.QCheckBox(text);control.setChecked(values[key]);controls[key]=control;fl.addWidget(control)
    fl.addWidget(label('Bu tercihler işlem onayı ve çakışma kontrollerini değiştirmez.','muted',True));layout.addWidget(f)
    f,fl=card();fl.addWidget(label('MKV işlemleri','section'))
    mkv_log=W.QCheckBox('MKV işlem günlüğü oluştur');mkv_log.setChecked(values['mkv_log']);controls['mkv_log']=mkv_log;fl.addWidget(mkv_log)
    mkv_backup=W.QCheckBox('Temizleme sonrası orijinal video yedeğini sakla');mkv_backup.setChecked(values['mkv_backup']);controls['mkv_backup']=mkv_backup;mkv_backup.setToolTip('Kapalıyken yalnız işlem sırasında geçici yedek tutulur; doğrulanmış çıktı tamamlandıktan sonra kaldırılır.');fl.addWidget(mkv_backup)
    fl.addWidget(label('Kapalıyken yeni log kaydı yazılmaz. Mevcut log dosyaları korunur.','muted',True));layout.addWidget(f)
    f,fl=card();fl.addWidget(label('Bağlantılar ve API anahtarları','section'));fl.addWidget(label('Anahtarlar bu Windows hesabında korunur; çeviri anahtarı yalnız oturumda tutulur.','muted',True))
    fl.addWidget(label('OMDb · IMDb puanları','section'))
    from ArsivAnalizi import OMDB_KEY_FILE
    from PosterMotoru import load_token,save_token
    omdb_key=W.QLineEdit(load_token(OMDB_KEY_FILE));initial_omdb_key=omdb_key.text();omdb_key.setEchoMode(W.QLineEdit.EchoMode.Password);omdb_key.setPlaceholderText('OMDb API anahtarı (isteğe bağlı)');fl.addWidget(omdb_key)
    fl.addWidget(label('IMDb puanı için OMDb anahtarı gerekir. Bu Windows hesabında DPAPI ile korunur; anahtar olmadan bölüm analizi çalışır.','muted',True))
    fl.addWidget(label('TMDB · Poster ve film bilgileri','section'))
    from PosterEkrani import KEYFILE
    from PosterMotoru import load_token,save_token
    token=W.QLineEdit(load_token(KEYFILE));initial_token=token.text();token.setEchoMode(W.QLineEdit.EchoMode.Password);token.setPlaceholderText('API anahtarı veya okuma erişim belirteci');fl.addWidget(token)
    fl.addWidget(label('Anahtarı boşaltıp kaydederek saklanan TMDB anahtarını silebilirsiniz.','muted',True))
    from AltyaziCeviriBaglantisi import open_connection
    fl.addWidget(button('Çeviri bağlantısı (Gemini / Microsoft)',lambda:open_connection(owner.studio),tooltip='Çeviri sağlayıcısını ve oturumluk anahtarı yönet.'))
    layout.addWidget(f)
    f,fl=card();fl.addWidget(label('Uygulama ve araçlar','section'));fl.addWidget(button('Bileşenleri kontrol et',owner.show_installation_status));fl.addWidget(label('Yerel ayarlar: '+str(SETTINGS_FILE.parent),'muted',True));layout.addWidget(f);layout.addStretch()
    def commit_settings():
        updated=dict(values)
        for key,control in controls.items():updated[key]=control.isChecked() if isinstance(control,W.QCheckBox) else control.currentText()
        updated['archive_root']=archive_root.text().strip()
        try:
            if omdb_key.text()!=initial_omdb_key:
                if omdb_key.text().strip():save_token(OMDB_KEY_FILE,omdb_key.text().strip())
                elif OMDB_KEY_FILE.exists():OMDB_KEY_FILE.unlink()
            if token.text()!=initial_token:
                if token.text().strip():save_token(KEYFILE,token.text().strip())
                elif KEYFILE.exists():KEYFILE.unlink()
            save(updated);apply_preferences(owner,updated);owner.return_to_workspace();owner.statusBar().showMessage('Ayarlar kaydedildi. Tema uygulandı; açılış tercihleri sonraki açılışta kullanılır.',10000)
        except Exception as exc:W.QMessageBox.warning(owner,'Ayarlar kaydedilemedi',str(exc))
    def restore_defaults():
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(dialog,'Varsayılan tercihler','Yalnız görünüm, altyazı ve diğer uygulama tercihleri sıfırlansın mı? API anahtarları, profiller ve dosyalar korunur.',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        reset=dict(DEFAULTS);reset['archive_root']=values.get('archive_root','')
        reset['last_width']=values.get('last_width',1180);reset['last_height']=values.get('last_height',760)
        save(reset);apply_preferences(owner,reset);owner.return_to_workspace()
    bar=W.QHBoxLayout();bar.addWidget(button('Varsayılan tercihleri yükle',restore_defaults,tooltip='API anahtarlarını, profilleri ve kaynak dosyaları silmeden tercihleri sıfırlar.'));bar.addStretch();bar.addWidget(button('Kaydet ve uygula',commit_settings,'primary'));outer.addLayout(bar)
    owner.show_auxiliary('Ayarlar',dialog)
