"""Session-only translation setup. No network calls or persisted credentials."""
from dataclasses import dataclass,field
from PySide6 import QtCore as C,QtGui as G
from PanelWidgets import W

PROVIDERS=(('Gemini','gemini'),('Microsoft Translator','microsoft'))
HELP={
 'gemini':'https://ai.google.dev/gemini-api/docs/api-key',
 'microsoft':'https://learn.microsoft.com/azure/ai-services/translator/create-translator-resource',
}

@dataclass(frozen=True)
class Connection:
    provider:str
    key:str=field(repr=False)
    region:str=''
    def __post_init__(self):
        import re
        if self.provider not in dict((code,name) for name,code in PROVIDERS):raise ValueError('Bir çeviri sağlayıcısı seçin.')
        if not self.key or len(self.key)>512 or any(ord(c)<33 or ord(c)==127 for c in self.key):raise ValueError('Anahtarı boşluk veya satır sonu olmadan girin.')
        if self.region and not re.fullmatch(r'[a-z0-9-]{1,40}',self.region):raise ValueError('Bölgeyi sağlayıcıda göründüğü biçimde yazın; örneğin westeurope.')
        if self.provider=='gemini' and self.region:raise ValueError('Gemini için bölge gerekmez.')

def session(owner):return getattr(owner,'_subtitle_translation_connection',None)

def refresh_buttons(owner):
    config=session(owner)
    label=dict((code,name) for name,code in PROVIDERS).get(config.provider) if config else None
    for page in owner.studio_workspace.editors:
        button=getattr(page,'translation_setup_button',None)
        if button is not None:button.setToolTip('Seçili metni Türkçeye çevir ('+(label if label else 'Ayarlar → Çeviri bağlantısı')+')')

class ConnectionDialog(W.QDialog):
    def __init__(self,page):
        super().__init__(page);self.owner=page.owner;self.setWindowTitle('Çeviri bağlantısı');self.setMinimumWidth(500)
        body=W.QVBoxLayout(self);body.setContentsMargins(24,20,24,20);body.setSpacing(12)
        heading=W.QLabel('Çeviri bağlantısı');heading.setObjectName('title');body.addWidget(heading)
        intro=W.QLabel('Anahtar yalnız uygulama açıkken bu oturumda tutulur. Bu ekran altyazı göndermez.');intro.setWordWrap(True);body.addWidget(intro)
        form=W.QFormLayout();form.setFieldGrowthPolicy(W.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.provider=W.QComboBox()
        for name,code in PROVIDERS:self.provider.addItem(name,code)
        self.key=W.QLineEdit();self.key.setEchoMode(W.QLineEdit.EchoMode.Password);self.key.setMaxLength(512);self.key.setPlaceholderText('Sağlayıcı hesabınızdaki API anahtarı')
        self.region=W.QLineEdit();self.region.setMaxLength(40);self.region.setPlaceholderText('Global kaynakta boş bırakılabilir')
        self.region_label=W.QLabel('Kaynak bölgesi')
        form.addRow('Sağlayıcı',self.provider);form.addRow('API anahtarı',self.key);form.addRow(self.region_label,self.region);body.addLayout(form)
        self.show_key=W.QCheckBox('Anahtarı göster');self.show_key.toggled.connect(lambda checked:self.key.setEchoMode(W.QLineEdit.EchoMode.Normal if checked else W.QLineEdit.EchoMode.Password));body.addWidget(self.show_key)
        self.account=W.QPushButton('Hesap oluşturma yardımını aç');self.account.clicked.connect(self.open_help);body.addWidget(self.account,0,C.Qt.AlignmentFlag.AlignLeft)
        note=W.QLabel('Çeviri yalnız Çevir komutuyla seçilen metin için başlatılır. Metin sağlayıcının sunucusuna gönderilir; API kullanımı sağlayıcının kotasına tabidir.');note.setWordWrap(True);note.setObjectName('muted');body.addWidget(note)
        self.status=W.QLabel();self.status.setWordWrap(True);body.addWidget(self.status)
        row=W.QHBoxLayout();self.forget=W.QPushButton('Bilgileri unut');self.forget.setEnabled(session(self.owner) is not None);self.forget.clicked.connect(self.forget_connection);row.addWidget(self.forget);row.addStretch()
        cancel=W.QPushButton('Vazgeç');cancel.clicked.connect(self.reject);row.addWidget(cancel)
        self.keep=W.QPushButton('Oturumda tut');self.keep.setObjectName('primary');self.keep.clicked.connect(self.keep_connection);row.addWidget(self.keep);body.addLayout(row)
        self._drafts={};self._provider=None
        current=session(self.owner)
        if current:
            self._drafts[current.provider]=(current.key,current.region);self.provider.setCurrentIndex(self.provider.findData(current.provider))
        self.provider.currentIndexChanged.connect(self.provider_changed);self.provider_changed()
    def provider_changed(self,*_):
        if self._provider:self._drafts[self._provider]=(self.key.text(),self.region.text())
        self._provider=self.provider.currentData();key,region=self._drafts.get(self._provider,('',''));self.key.setText(key);self.region.setText(region)
        microsoft=self._provider=='microsoft';self.region.setVisible(microsoft);self.region_label.setVisible(microsoft)
        self.show_key.setChecked(False);self.status.setText('Henüz bağlantı sınaması yapılmadı.')
    def open_help(self):G.QDesktopServices.openUrl(C.QUrl(HELP[self.provider.currentData()]))
    def keep_connection(self):
        try:config=Connection(self.provider.currentData(),self.key.text().strip(),self.region.text().strip() if self._provider=='microsoft' else '')
        except ValueError as error:self.status.setText(str(error));return
        self.owner._subtitle_translation_connection=config;refresh_buttons(self.owner);self.accept()
    def forget_connection(self):
        self.owner._subtitle_translation_connection=None;self.key.clear();self.region.clear();self._drafts.clear();self.forget.setEnabled(False);self.status.setText('Oturumdaki bağlantı bilgileri unutuldu.');refresh_buttons(self.owner)

def open_connection(page):
    dialog=ConnectionDialog(page)
    try:dialog.exec()
    finally:dialog.key.clear();dialog.region.clear();dialog._drafts.clear();dialog.deleteLater()

def install(page,grid,column):
    button=W.QToolButton();button.setText('Çevir');button.setAccessibleName('Seçili metni çevir')
    button.setToolTip('Seçili sözcük/cümleyi Türkçeye çevir; bağlantı Ayarlar bölümündedir.')
    button.clicked.connect(lambda:translate_selection(page))
    grid.addWidget(button,0,column);page.translation_setup_button=button

def translate_text(connection,text,target='tr',request=None):
    """Translate text on a worker thread; never include secrets in errors."""
    import json,urllib.request,urllib.error
    if not text.strip():raise ValueError('Çevrilecek metni seçin.')
    if len(text)>5000:raise ValueError('Tek seferde en fazla 5000 karakter çevrilebilir.')
    if connection.provider=='microsoft':
        url='https://api.cognitive.microsofttranslator.com/translate?api-version=3.0&to='+target
        headers={'Content-Type':'application/json','Ocp-Apim-Subscription-Key':connection.key}
        if connection.region:headers['Ocp-Apim-Subscription-Region']=connection.region
        payload=[{'Text':text}]
    elif connection.provider=='gemini':
        url='https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent'
        headers={'Content-Type':'application/json','x-goog-api-key':connection.key}
        payload={'contents':[{'parts':[{'text':'Translate this subtitle to Turkish. Preserve line breaks, names and formatting; reply ONLY with the translation.\n'+text}]}],'generationConfig':{'temperature':0.1}}
    else:raise ValueError('Bilinmeyen çeviri sağlayıcısı.')
    sender=request or urllib.request.urlopen
    try:
        req=urllib.request.Request(url,data=json.dumps(payload,ensure_ascii=False).encode('utf8'),headers=headers,method='POST')
        with sender(req,timeout=20) as response:result=json.load(response)
        if connection.provider=='microsoft':translated=result[0]['translations'][0]['text']
        else:translated=''.join(part.get('text','') for part in result['candidates'][0]['content']['parts'])
        if not isinstance(translated,str) or not translated.strip():raise ValueError('Çeviri yanıtı boş.')
        return translated.strip()
    except urllib.error.HTTPError as error:
        # Provider error bodies/URLs must never expose the token in the UI or logs.
        raise ValueError('Çeviri sağlayıcısı HTTP '+str(error.code)+' hatası döndürdü. Anahtar, kota ve servis ayarlarını kontrol edin.') from None
    except (urllib.error.URLError,TimeoutError):
        raise ValueError('Çeviri sunucusuna bağlanılamadı. İnternet bağlantısını kontrol edin.') from None
    except (KeyError,IndexError,TypeError,ValueError) as error:
        if isinstance(error,ValueError) and str(error)=='Çeviri yanıtı boş.':raise
        raise ValueError('Çeviri sağlayıcısından beklenmeyen yanıt geldi.') from None

def translate_selection(page):
    connection=session(page.owner)
    if connection is None:
        W.QMessageBox.information(page,'Çeviri bağlantısı','Önce Ayarlar → Çeviri bağlantısı bölümünden API anahtarınızı ekleyin.')
        return
    cursor=page.text.textCursor()
    selected=cursor.hasSelection()
    original=cursor.selectedText().replace('\u2029','\n') if selected else page.text.toPlainText()
    if not original.strip():
        W.QMessageBox.information(page,'Çevir','Önce bir sözcük, cümle veya altyazı satırı seçin.')
        return
    start,end=cursor.selectionStart(),cursor.selectionEnd()
    source_text=page.text.toPlainText()
    row=page.active_row
    source_path=page.path
    source_cues=page.cues
    def work(cancel,progress):
        if cancel.is_set():return None
        progress('Seçili metin çeviriliyor…')
        translated=translate_text(connection,original)
        return None if cancel.is_set() else translated
    def done(translated):
        if translated is None:return
        if page.path!=source_path or page.cues is not source_cues or page.active_row!=row or page.text.toPlainText()!=source_text:
            W.QMessageBox.warning(page,'Çeviri','Metin işlem sırasında değişti; çeviri uygulanmadı.');return
        reply=W.QMessageBox.question(page,'Çeviriyi uygula?',
            'Önerilen çeviri:\n\n'+translated+'\n\nSeçili metnin yerine yazılsın mı?',
            W.QMessageBox.StandardButton.Yes|W.QMessageBox.StandardButton.No,
            W.QMessageBox.StandardButton.No)
        if reply!=W.QMessageBox.StandardButton.Yes:return
        editor=page.text.textCursor()
        if selected:
            editor.setPosition(start)
            editor.setPosition(end,editor.MoveMode.KeepAnchor)
            editor.insertText(translated)
        else:page.text.setPlainText(translated)
        page.commit()
    page.owner.run_task(work,done)

