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
        if button is not None:button.setToolTip('Çeviri bağlantısı: '+(label+' · Bu oturumda, henüz sınanmadı' if label else 'Sağlayıcı hesabını bağlayın'))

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
        note=W.QLabel('Ücretsiz kullanım sağlayıcı hesabının kotasına bağlıdır. Uygulama ücretli plana geçiş yapmaz. Canlı çeviri ve kalite karşılaştırması sonraki aşamada etkinleştirilecek.');note.setWordWrap(True);note.setObjectName('muted');body.addWidget(note)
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
    button=W.QToolButton();button.setText('Çeviri…');button.setAccessibleName('Çeviri bağlantısı');button.setToolTip('Çeviri bağlantısını hazırla');button.clicked.connect(lambda:open_connection(page));grid.addWidget(button,0,column);page.translation_setup_button=button
