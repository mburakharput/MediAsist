"""Non-overwriting exports of current subtitle drafts in explicit formats."""
import copy,re
from pathlib import Path
from AltyaziAraclari import validate_cues
from AltyaziMotoru import stamp
from SubMetin import srt_bytes
from AssDisAktarim import render_ass
from GuvenliDosya import exclusive_write
FORMATS={'SRT altyazısı (*.srt)':'.srt','ASS altyazısı (*.ass)':'.ass','WebVTT altyazısı (*.vtt)':'.vtt'}


def render(cues,suffix,options=None,indices=None):
    validate_cues(cues)
    if suffix=='.srt':return srt_bytes(cues)
    if suffix=='.ass':return render_ass(cues,options,indices).encode('utf-8-sig')
    if suffix=='.vtt':
        blocks=[]
        for i,cue in enumerate(cues,1):
            text=re.sub(r'\{\\[^}]*\}','',cue['text'])
            text=re.sub(r'</?font\b[^>]*>','',text,flags=re.I)
            blocks.append(str(i)+'\n'+stamp(cue['start']).replace(',','.')+' --> '+stamp(cue['end']).replace(',','.')+'\n'+text)
        return ('WEBVTT\n\n'+'\n\n'.join(blocks)+'\n').encode('utf-8')
    raise ValueError('Desteklenmeyen dışa aktarma biçimi.')


def export_copy(source,target,cues,options=None,indices=None):
    source,target=Path(source),Path(target)
    if source.resolve()==target.resolve():raise ValueError('Kaynak dosyanın üzerine dışa aktarılmaz. Farklı bir ad seçin.')
    content=render(cues,target.suffix.lower(),options,indices)
    return exclusive_write(target,content)


def open_dialog(page):
    from PanelWidgets import W
    if not page.path or not page.cues:
        page.owner.statusBar().showMessage('Önce bir altyazı açın.',6000);return None
    try:
        cues=copy.deepcopy(page.cues)
        if page.active_row>=0:cues[page.active_row]=page.editor_value()
        name,selected=W.QFileDialog.getSaveFileName(page,'Farklı kaydet · ASS efektleri SRT/WebVTT biçiminde korunmaz',str(page.path.with_name(page.path.stem+'.disaktarilmis.srt')),';;'.join(FORMATS))
        if not name:return None
        suffix=FORMATS.get(selected)
        if suffix is None:raise ValueError('SRT, ASS veya WebVTT biçimini seçin.')
        target=Path(name)
        if target.suffix.lower()!=suffix:
            target=target.with_suffix(suffix) if target.suffix.lower() in FORMATS.values() else Path(str(target)+suffix)
        options,indices=None,None
        if suffix=='.ass' and page.ass_controls['toggle'].isChecked():options,indices=page.ass_controls['preview_options']()
        export_copy(page.path,target,cues,options,indices)
        page.owner.statusBar().showMessage('Ayrı dosya dışa aktarıldı: '+str(target)+' · Açık dosya değişmedi.',8000)
        return target
    except Exception as error:
        page.owner.show_notice('Dışa aktarılamadı',str(error));return None
