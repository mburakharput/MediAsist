"""ASS export with explicit styling; source SRT cues are never modified.

References: https://aegisub.org/docs/latest/ass_tags/
https://github.com/SubtitleEdit/subtitleedit/blob/main/docs/reference/subrip.md
"""
from html.parser import HTMLParser
import math
import re

from AltyaziBicimIslemleri import POSITION, POSITION_ACTIONS


def color(value):
    if not isinstance(value,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',value):
        raise ValueError('Renk #RRGGBB biçiminde olmalı.')
    return '&H'+value[5:7]+value[3:5]+value[1:3]+'&'


class Markup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output=[];self.stack=[];self.fonts=[]

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='br':self.output.append(r'\N');return
        if tag in ('i','b','u','s'):
            self.output.append('{'+chr(92)+tag+'1}');self.stack.append((tag,'{'+chr(92)+tag+'0}'));return
        if tag!='font':raise ValueError('ASS aktarımında desteklenmeyen metin etiketi: '+tag)
        previous=self.fonts[-1] if self.fonts else {}
        current=dict(previous);opening=[];closing=[]
        for key,code in [('color','c'),('face','fn'),('size','fs')]:
            if key not in attrs:continue
            value=attrs[key]
            if key=='color':value=color(value)
            elif key=='size':
                if not value or not value.isdigit() or not 8<=int(value)<=300:raise ValueError('Metindeki yazı boyutu geçersiz.')
            elif not value or any(c in value for c in ',\r\n{}'+chr(92)):raise ValueError('Metindeki yazı tipi geçersiz.')
            opening.append(chr(92)+code+value);closing.append(chr(92)+code+previous.get(key,''));current[key]=value
        if opening:self.output.append('{'+''.join(opening)+'}')
        self.fonts.append(current);self.stack.append(('font','{'+''.join(closing)+'}' if closing else ''))

    def handle_endtag(self,tag):
        if tag=='br':return
        if not self.stack or self.stack[-1][0]!=tag:raise ValueError('Altyazıda iç içe biçim etiketleri eşleşmiyor.')
        self.output.append(self.stack.pop()[1])
        if tag=='font':self.fonts.pop()

    def handle_data(self,data):
        if any(c in data for c in ('{','}',chr(92))):
            raise ValueError('ASS aktarımında düz metindeki süslü parantez ve ters eğik çizgileri önce kontrol edin.')
        self.output.append(data.replace('\r\n','\n').replace('\r','\n').replace('\n',r'\N'))


def ass_text(text):
    positions=POSITION.findall(text)
    parser=Markup();parser.feed(POSITION.sub('',text));parser.close()
    if parser.stack:raise ValueError('Altyazıda kapatılmamış biçim etiketi var.')
    return (positions[0] if positions else '')+''.join(parser.output)


def number(settings,key,default,minimum,maximum,integer=False):
    value=settings.get(key,default)
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not minimum<=value<=maximum or (integer and int(value)!=value):
        raise ValueError('Geçersiz ASS ayarı: '+key)
    return int(value) if integer else value


def timestamp(milliseconds):
    if type(milliseconds) is not int or not 0<=milliseconds<360000000:
        raise ValueError('Geçersiz altyazı zamanı.')
    cs=milliseconds//10
    return f'{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}'


def render_ass(cues,settings=None,indices=None):
    settings=dict(settings or {})
    if not cues:raise ValueError('Önce altyazı ekleyin.')
    width=number(settings,'width',1920,1,16384,True);height=number(settings,'height',1080,1,16384,True)
    size=number(settings,'size',48,8,300)
    outline=number(settings,'outline',2,0,20);shadow=number(settings,'shadow',1,0,20)
    rotation=number(settings,'rotation',0,-360,360)
    fade_in=number(settings,'fade_in',0,0,60000,True);fade_out=number(settings,'fade_out',0,0,60000,True)
    alignment=number(settings,'alignment',0,0,9,True)
    font=settings.get('font','Arial')
    if not isinstance(font,str) or not font.strip() or any(c in font for c in ',\r\n{}'+chr(92)):
        raise ValueError('Yazı tipi adı geçersiz.')
    primary=color(settings.get('color','#ffffff'));border=color(settings.get('border_color','#000000'))
    placement=settings.get('placement','normal')
    if placement not in ('normal','fixed','move'):raise ValueError('Konum türü geçersiz.')
    coords={k:number(settings,k,0,0,width if k.startswith('x') else height,True) for k in ('x','y','x2','y2')}
    selected=set(range(len(cues))) if indices is None else set(indices)
    if any(type(i) is not int or not 0<=i<len(cues) for i in selected):raise ValueError('Satır seçimi geçersiz.')
    header=f'''[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,1,2,30,30,30,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    lines=[]
    for i,cue in enumerate(cues):
        start=timestamp(cue['start']);end=timestamp(cue['end'])
        if cue['end']-cue['start']<10 or not cue['text'].strip():raise ValueError('ASS satırı boş veya süresi çok kısa.')
        text=ass_text(cue['text'])
        if i in selected:
            if fade_in+fade_out>cue['end']-cue['start']:raise ValueError('Görünme/kaybolma süresi satır süresini aşıyor.')
            tags=chr(92)+'fn'+font+chr(92)+'fs'+str(size)+r'\c'+primary+r'\3c'+border+r'\bord'+str(outline)+r'\shad'+str(shadow)+r'\frz'+str(rotation)
            if alignment:
                text=POSITION.sub('',text);tags+=r'\an'+str(alignment)
            if placement=='fixed':tags+=r'\pos('+str(coords['x'])+','+str(coords['y'])+')'
            elif placement=='move':tags+=r'\move('+','.join(str(coords[k]) for k in ('x','y','x2','y2'))+')'
            if fade_in or fade_out:tags+=r'\fad('+str(fade_in)+','+str(fade_out)+')'
            text='{'+tags+'}'+text
        lines.append(f'Dialogue: 0,{start},{end},Default,,0,0,0,,{text}')
    return header+'\n'.join(lines)+'\n'


def install_ass_controls(page,parent_layout):
    """Compact advanced panel; effects are exported separately from source SRT."""
    from pathlib import Path
    import copy
    import os
    import tempfile
    from PySide6 import QtWidgets as W
    toggle=W.QToolButton();toggle.setText('Gelişmiş konum ve efektler · ASS');toggle.setCheckable(True)
    parent_layout.addWidget(toggle)
    panel=W.QWidget();grid=W.QGridLayout(panel);panel.setVisible(False)
    toggle.toggled.connect(panel.setVisible);parent_layout.addWidget(panel)
    fields={}
    def spin(key,title,default,minimum,maximum,row,column):
        control=W.QSpinBox();control.setRange(minimum,maximum);control.setValue(default)
        fields[key]=control;grid.addWidget(W.QLabel(title),row,column*2);grid.addWidget(control,row,column*2+1)
        return control
    def choice(key,title,values,row,column):
        control=W.QComboBox();control.addItems(values);fields[key]=control
        grid.addWidget(W.QLabel(title),row,column*2);grid.addWidget(control,row,column*2+1)
        return control
    spin('width','Video genişliği',1920,1,16384,0,0);spin('height','Video yüksekliği',1080,1,16384,0,1)
    font=W.QFontComboBox();fields['font']=font;grid.addWidget(W.QLabel('Yazı tipi'),1,0);grid.addWidget(font,1,1)
    spin('size','Yazı boyutu',48,8,300,1,1)
    choice('alignment','Ekran konumu',['Mevcut konumu koru',*POSITION_ACTIONS],2,0)
    placement=choice('placement','Yerleşim',['Normal','Sabit koordinat','Hareket'],2,1)
    spin('x','Başlangıç X',960,0,16384,3,0);spin('y','Başlangıç Y',540,0,16384,3,1)
    spin('x2','Bitiş X',960,0,16384,4,0);spin('y2','Bitiş Y',100,0,16384,4,1)
    spin('outline','Kenarlık kalınlığı',2,0,20,5,0);spin('shadow','Gölge',1,0,20,5,1)
    spin('rotation','Döndürme (derece)',0,-360,360,6,0)
    palette={'Beyaz':'#ffffff','Sarı':'#ffff00','Kırmızı':'#ff0000','Yeşil':'#00ff00','Mavi':'#0000ff','Siyah':'#000000'}
    choice('color','Yazı rengi',list(palette),6,1)
    choice('border_color','Kenarlık rengi',['Siyah',*list(palette)[:-1]],7,0)
    choice('scope','Efekt uygulanacak satırlar',['Seçili satırlar','Tüm satırlar'],7,1)
    spin('fade_in','Görünme süresi (ms)',0,0,60000,8,0);spin('fade_out','Kaybolma süresi (ms)',0,0,60000,8,1)
    note=W.QLabel('Konumlar seçildiğinde otomatik uygulanır. Bu gelişmiş efektler ayrı ASS dosyasına aktarılır; video boyutunu doğru girin. Hareket ve geçiş için Satırı oynat düğmesini kullanın. SRT desteği oynatıcıya göre değişir.')
    note.setWordWrap(True);grid.addWidget(note,9,0,1,4)
    def refresh_placement():
        for key in ('x','y'):fields[key].setEnabled(placement.currentIndex()>0)
        for key in ('x2','y2'):fields[key].setEnabled(placement.currentIndex()==2)
    placement.currentIndexChanged.connect(refresh_placement);refresh_placement()
    def preview_options():
        options={key:control.value() for key,control in fields.items() if isinstance(control,W.QSpinBox)}
        options.update(font=font.currentFont().family(),color=palette[fields['color'].currentText()],
                       border_color=palette[fields['border_color'].currentText()],
                       alignment=POSITION_ACTIONS.get(fields['alignment'].currentText(),0),
                       placement=('normal','fixed','move')[placement.currentIndex()])
        rows=set(range(len(page.cues))) if fields['scope'].currentIndex()==1 else {index.row() for index in page.lines.selectionModel().selectedRows()}
        if not rows and page.active_row>=0:rows={page.active_row}
        return options,rows
    def preview_changed(*_):
        if page.video_panel is not None:page.video_panel.preview_current_cue()
    toggle.toggled.connect(preview_changed)
    for control in fields.values():
        if isinstance(control,W.QSpinBox):control.valueChanged.connect(preview_changed)
        else:control.currentTextChanged.connect(preview_changed)
    def fit_coordinates():
        for name in ('x','x2'):fields[name].setMaximum(fields['width'].value())
        for name in ('y','y2'):fields[name].setMaximum(fields['height'].value())
    fields['width'].valueChanged.connect(fit_coordinates);fields['height'].valueChanged.connect(fit_coordinates);fit_coordinates()

    def export():
        try:
            cues=copy.deepcopy(page.cues)
            if page.active_row>=0:cues[page.active_row]=page.editor_value()
            rows=None
            if fields['scope'].currentIndex()==0:
                rows={index.row() for index in page.lines.selectionModel().selectedRows()}
                if not rows and page.active_row>=0:rows={page.active_row}
                if not rows:raise ValueError('Önce bir altyazı satırı seçin.')
            options={key:control.value() for key,control in fields.items() if isinstance(control,W.QSpinBox)}
            options.update(font=font.currentFont().family(),color=palette[fields['color'].currentText()],
                           border_color=palette[fields['border_color'].currentText()],
                           alignment=POSITION_ACTIONS.get(fields['alignment'].currentText(),0),
                           placement=('normal','fixed','move')[placement.currentIndex()])
            content=render_ass(cues,options,rows)
            suggested=str(page.path.with_suffix('.ass')) if page.path else 'altyazi.ass'
            filename,_=W.QFileDialog.getSaveFileName(page,'ASS altyazısı dışa aktar',suggested,'ASS altyazısı (*.ass)')
            if not filename:return
            target=Path(filename)
            if target.suffix.lower()!='.ass':target=Path(str(target)+'.ass')
            if page.path and target.resolve()==page.path.resolve():raise ValueError('Kaynak altyazının üzerine ASS yazılamaz.')
            with tempfile.NamedTemporaryFile(dir=target.parent,prefix='.mediassist-ass-',suffix='.partial',delete=False) as stream:
                temporary=Path(stream.name)
                try:
                    stream.write(content.encode('utf-8-sig'));stream.flush();os.fsync(stream.fileno())
                except BaseException:
                    stream.close();temporary.unlink(missing_ok=True);raise
            try:os.replace(temporary,target)
            finally:temporary.unlink(missing_ok=True)
            page.owner.statusBar().showMessage('ASS dosyası oluşturuldu: '+target.name,7000)
        except Exception as exc:W.QMessageBox.warning(page,'ASS dışa aktarılamadı',str(exc))
    export_button=W.QPushButton('ASS olarak dışa aktar');export_button.clicked.connect(export)
    grid.addWidget(export_button,10,0,1,4)
    return dict(toggle=toggle,panel=panel,fields=fields,export_button=export_button,preview_options=preview_options)
