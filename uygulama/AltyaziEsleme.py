"""Conservative episode matching; explicit bidirectional matching with safe destination planning."""
import os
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
def selected_suffix(path,language=True,forced=True,sdh=True):
    parts=suffix_tags(path).split('.')[1:]
    result=[]
    for part in parts:
        key=part.casefold()
        keep=forced if key=='forced' else sdh if key in {'sdh','cc','hi'} else language
        if keep:result.append(part)
    return ''.join('.'+part for part in result)

def plan(videos,subtitles,manual=None,preserve=True,rename_video=False,*,preserve_forced=None,preserve_sdh=None):
    forced=preserve if preserve_forced is None else preserve_forced
    sdh=preserve if preserve_sdh is None else preserve_sdh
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
        target=video.with_name(video.stem+selected_suffix(sub,preserve,forced,sdh)+sub.suffix) if video else None
        state=reason if video else ('Birden fazla aday: elle seçin' if candidates else 'Eşleşme yok: elle seçin')
        if video and episode(sub) is not None and episode(video)!=episode(sub) and chosen is None:video=None;target=None;state='Bölüm bilgisi farklı'
        jobs=[]
        if video:
            if rename_video:
                tags=suffix_tags(sub)
                stem=sub.stem[:-len(tags)] if tags else sub.stem
                target=video.with_name(stem+video.suffix)
                jobs=[(video,target),(sub,video.parent/sub.name)]
            else:jobs=[(sub,target)]
        rows.append(dict(source=sub,video=video,target=target,state=state,jobs=jobs))
    from collections import Counter
    counts=Counter(str(t.resolve()).casefold() for r in rows for s,t in r['jobs'])
    video_counts=Counter(str(r['video'].resolve()).casefold() for r in rows if r['video'])
    for r in rows:
        if r['target']:
            errors=validate(r['jobs'])
            if any(counts[str(t.resolve()).casefold()]>1 for s,t in r['jobs']):errors.append('Aynı hedefe birden fazla dosya')
            if rename_video and video_counts[str(r['video'].resolve()).casefold()]>1:errors.append('Bir video için birden fazla altyazı seçildi; elle tek eş seçin')
            if errors:r['state']='Çakışma: '+errors[0];r['blocked']=True
            elif all(s==t for s,t in r['jobs']):r['state']='Zaten aynı'
    return rows

def audit_archive(folder,cancel=None,progress=None):
    folder=Path(folder).resolve();videos=[];subtitles=[]
    cancelled=lambda:cancel is not None and cancel.is_set()
    for root,dirs,files in os.walk(folder,followlinks=False):
        if cancelled():break
        parent=Path(root)
        dirs[:]=[name for name in dirs if not (parent/name).is_symlink() and not (hasattr(parent/name,'is_junction') and (parent/name).is_junction())]
        if progress:progress('Arşiv denetleniyor: '+str(parent))
        for name in files:
            if cancelled():break
            path=parent/name
            if path.is_symlink():continue
            if path.suffix.lower() in VIDEO:videos.append(path)
            elif path.suffix.lower() in SUB:subtitles.append(path)
    videos.sort(key=lambda path:str(path).casefold());subtitles.sort(key=lambda path:str(path).casefold())

    by_stem={};by_episode={};video_titles={}
    for video in videos:
        by_stem.setdefault(video.stem.casefold(),[]).append(video)
        number=episode(video)
        if number is not None:by_episode.setdefault(number,[]).append(video)
        video_titles[video]=title(video)
    findings=[];matched_videos=set();matched_subtitles=set();ambiguous=[]
    for subtitle in subtitles:
        if cancelled():break
        tags=suffix_tags(subtitle);base=subtitle.stem[:-len(tags)] if tags else subtitle.stem
        candidates=by_stem.get(base.casefold(),[])
        if not candidates:
            number=episode(subtitle)
            candidates=by_episode.get(number,[]) if number is not None else []
            subtitle_title=title(subtitle)
            if subtitle_title:candidates=[video for video in candidates if video_titles[video]==subtitle_title]
        if len(candidates)==1:
            matched_videos.add(candidates[0]);matched_subtitles.add(subtitle)
        elif candidates:
            ambiguous.append((subtitle,candidates))

    for video in videos:
        if cancelled():break
        if video not in matched_videos:
            findings.append(dict(category='Altyazı eksik',path=video,detail='Bu video için güvenilir bir eş altyazı bulunamadı.'))
    for subtitle in subtitles:
        if cancelled():break
        if subtitle in matched_subtitles:continue
        match=next((entry for entry in ambiguous if entry[0]==subtitle),None)
        if match:
            related=', '.join(path.name for path in match[1])
            findings.append(dict(category='Belirsiz eşleşme',path=subtitle,detail='Olası videolar: '+related))
        else:
            findings.append(dict(category='Eşleşmeyen altyazı',path=subtitle,detail='Bu altyazı için güvenilir bir video bulunamadı.'))

    identities={}
    for video in videos:
        number=episode(video)
        if number is not None:identities.setdefault((title(video),number),[]).append(video)
    for (_,number),episodes in identities.items():
        if len(episodes)>1:
            names=', '.join(path.name for path in episodes)
            findings.append(dict(category='Bölüm kimliği tekrarı',path=episodes[0],detail=f'{number[0]:02}x{number[1]:02} kimliği birden fazla videoda bulundu: {names}'))
    return dict(findings=findings,video_count=len(videos),subtitle_count=len(subtitles),cancelled=cancelled())
