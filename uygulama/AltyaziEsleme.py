"""Conservative episode matching; videos are never renamed."""
import re
from pathlib import Path
from Profiller import metadata, validate
VIDEO={'.mkv','.mp4','.avi','.m4v','.ts','.wmv','.mov','.webm'}
SUB={'.srt','.ass','.ssa','.vtt','.sub','.idx'}
TAGS={'tr','tur','turkish','en','eng','english','de','deu','ger','fr','fra','fre','es','spa','it','ita','ar','ara','ru','rus','pt','por','ja','jpn','ko','kor','zh','chi','zho','forced','sdh','cc','hi','default'}
def episode(path):
    stem=Path(path).stem
    # Normalize 1x02 before using the shared S01E02 / E02 parser.
    stem=re.sub(r'(?i)(?<!\w)(\d{1,2})x(\d{1,3})(?!\d)',lambda m:f'S{int(m[1]):02}E{int(m[2]):02}',stem)
    try:d=metadata(stem+'.srt','Dizi')
    except ValueError:return None
    if not d['number']:return None
    return (int(d['season']),int(d['number']),int(d.get('number_last') or d['number']))
def title(path):
    stem=re.sub(r'(?i)(?<!\w)(\d{1,2})x(\d{1,3})(?!\d)',lambda m:f'S{int(m[1]):02}E{int(m[2]):02}',Path(path).stem)
    try:return re.sub(r'[^\w]','',metadata(stem+'.srt','Dizi')['title'].casefold())
    except ValueError:return ''
def suffix_tags(path):
    parts=re.split(r'[. _-]+',Path(path).stem);out=[]
    while parts and parts[-1].casefold() in TAGS:out.insert(0,parts.pop())
    return ''.join('.'+s for s in out)
def plan(videos,subtitles,manual=None,preserve=True):
    videos=list(map(Path,videos));manual=manual or {};rows=[]
    for sub in map(Path,subtitles):
        chosen=manual.get(str(sub));reason=''
        if chosen is not None:
            candidates=[v for v in videos if str(v)==chosen];reason='Elle eşleştirildi'
        else:
            exact=[v for v in videos if sub.stem.casefold()==(v.stem+suffix_tags(sub)).casefold() or sub.stem.casefold()==v.stem.casefold()]
            candidates=exact
            if not candidates:
                ep=episode(sub)
                candidates=[v for v in videos if ep is not None and episode(v)==ep]
                same=[v for v in candidates if title(v)==title(sub)]
                if same:candidates=same
                elif title(sub):candidates=[]
            reason='Bölüm eşleşti'
        video=candidates[0] if len(candidates)==1 else None
        target=sub.with_name(video.stem+(suffix_tags(sub) if preserve else '')+sub.suffix) if video else None
        state=reason if video else ('Birden fazla aday: elle seçin' if candidates else 'Eşleşme yok: elle seçin')
        if video and episode(sub) is not None and episode(video)!=episode(sub) and chosen is None:video=None;target=None;state='Bölüm bilgisi farklı'
        rows.append(dict(source=sub,video=video,target=target,state=state))
    jobs=[(r['source'],r['target']) for r in rows if r['target']]
    from collections import Counter
    counts=Counter(str(t.resolve()).casefold() for s,t in jobs)
    for r in rows:
        if r['target']:
            errors=validate([(r['source'],r['target'])])
            if counts[str(r['target'].resolve()).casefold()]>1:errors.append('Aynı hedefe birden fazla altyazı')
            if errors:r['state']='Çakışma: '+errors[0];r['blocked']=True
            elif r['source']==r['target']:r['state']='Zaten aynı'
    return rows
