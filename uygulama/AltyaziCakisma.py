"""Conservative overlap proposals; shrink intervals, never infer speech timing."""
import copy,html,math,re
from AltyaziAraclari import validate_cues


def reading_time(cue):
    text=re.sub(r'<[^>]*>|\{[^}]*\}','',cue['text'])
    return max(500,math.ceil(len(html.unescape(text))/25*1000))


def suggest(cues,gap=10,max_adjust=300):
    validate_cues(cues)
    after=copy.deepcopy(cues);active=[]
    for i in sorted(range(len(after)),key=lambda i:(after[i]['start'],i)):
        cue=after[i];active=[j for j in active if after[j]['end']>cue['start']]
        if len(active)==1:
            previous=after[active[0]]
            adjustment=previous['end']-cue['start']+gap
            # Same-start, nested and large overlaps may be intentional dialogue.
            if previous['start']<cue['start'] and previous['end']<cue['end'] and adjustment<=max_adjust:
                end=cue['start']-gap
                if end-previous['start']>=reading_time(previous):previous['end']=end
                else:
                    start=previous['end']+gap
                    if cue['end']-start>=reading_time(cue):cue['start']=start
        active.append(i)
    validate_cues(after)
    remaining=[];active=[]
    for i in sorted(range(len(after)),key=lambda i:(after[i]['start'],i)):
        active=[j for j in active if after[j]['end']>after[i]['start']]
        remaining.extend((j,i) for j in active);active.append(i)
    return after,remaining


def open_preview(page):
    from StudioAraclari import preview
    from PanelWidgets import W
    if not page.cues:
        page.owner.statusBar().showMessage('Önce bir altyazı açın.',6000);return False
    try:
        cues=copy.deepcopy(page.cues)
        if page.active_row>=0:cues[page.active_row]=page.editor_value()
        after,remaining=suggest(cues)
        if after==cues:
            page.owner.show_notice('Çakışma kontrolü',f'{len(remaining)} çakışma elle kontrol gerektiriyor. Güvenli küçük düzeltme önerisi yok.' if remaining else 'Zaman çakışması bulunmadı.')
            return False
        note=('Öneri: 10 ms boşluk; en az 500 ms ve en fazla 25 karakter/sn okuma süresi. '
              '300 ms üzerindeki, aynı anda başlayan veya iç içe çakışmalar otomatik değiştirilmez. '
              f'{len(remaining)} çakışma elle kontrol gerektiriyor. Konuşmayı videodan dinleyerek doğrulayın.')
        return preview(page,'Çakışma düzeltme önerisi',after,note)
    except Exception as error:
        W.QMessageBox.warning(page,'Çakışma önerisi oluşturulamadı',str(error));return False
