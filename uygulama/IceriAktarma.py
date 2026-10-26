"""Safe ZIP staging and cancellable mixed file/folder discovery.
Original archives are never changed. No extractall and no executable content.
"""
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from GuvenliDosya import check_cancel, Cancelled
from Profiller import component, metadata
from Yollar import ANA_KLASOR
VIDEO={'.mkv','.mp4','.avi','.m4v','.ts','.wmv','.mov','.webm'}
SUB={'.srt','.ass','.ssa','.vtt','.sub','.idx'}
SUPPORTED=VIDEO|SUB
ARCHIVE_SUFFIXES={'.zip','.rar'}

def is_archive(path):
    return Path(path).suffix.lower() in ARCHIVE_SUFFIXES or bool(re.fullmatch(r'(?i)\.r\d{2}',Path(path).suffix))
MAX_ENTRIES=20000
MAX_TOTAL=200*1024**3

def safe_member(info):
    name=info.filename.replace('\\','/')
    path=PurePosixPath(name)
    if not name or name.startswith('/') or any(p in ('','..','.') for p in name.rstrip('/').split('/')):
        raise ValueError('ZIP içinde güvensiz yol: '+name)
    if stat.S_ISLNK(info.external_attr>>16):raise ValueError('ZIP bağlantı dosyası içeriyor: '+name)
    for part in path.parts:component(part)
    if info.flag_bits & 1:raise ValueError('Şifreli ZIP desteklenmiyor: '+name)
    return path

def extract_zip(path,staging=None,cancel=None,progress=None):
    path=Path(path).resolve()
    staging=Path(staging or ANA_KLASOR/'IceriAktarilanlar')
    staging.mkdir(parents=True,exist_ok=True)
    destination=Path(tempfile.mkdtemp(prefix='zip_',dir=staging))
    try:
        with zipfile.ZipFile(path) as archive:
            entries=archive.infolist()
            if len(entries)>MAX_ENTRIES:raise ValueError('ZIP çok fazla kayıt içeriyor.')
            names=set();chosen=[];total=0
            for info in entries:
                check_cancel(cancel);relative=safe_member(info)
                if info.is_dir():continue
                if relative.suffix.lower() not in SUPPORTED:continue
                key=str(relative).casefold()
                if key in names:raise ValueError('ZIP içinde aynı hedef adı tekrarlanıyor: '+str(relative))
                names.add(key);total+=info.file_size
                if total>MAX_TOTAL:raise ValueError('ZIP açılmış boyut sınırını aşıyor (200 GB).')
                if info.file_size>64*1024**2 and info.file_size>max(1,info.compress_size)*500:raise ValueError('ZIP olağandışı sıkıştırma oranı içeriyor.')
                chosen.append((info,relative))
            if total+100*1024**2>shutil.disk_usage(staging).free:raise ValueError('ZIP açmak için boş alan yetersiz.')
            files=[]
            for index,(info,relative) in enumerate(chosen,1):
                check_cancel(cancel)
                if progress:progress(f'ZIP açılıyor {index}/{len(chosen)}: {relative.name}')
                target=destination.joinpath(*relative.parts)
                if len(str(target))>245:raise ValueError('ZIP içindeki dosya yolu Windows için çok uzun: '+relative.name)
                target.parent.mkdir(parents=True,exist_ok=True);written=0
                with archive.open(info) as reader,target.open('xb') as writer:
                    for chunk in iter(lambda:reader.read(4*1024**2),b''):
                        check_cancel(cancel);written+=len(chunk)
                        if written>info.file_size:raise ValueError('ZIP boyut bilgisi uyuşmuyor.')
                        writer.write(chunk)
                    writer.flush();os.fsync(writer.fileno())
                if written!=info.file_size:raise ValueError('ZIP eksik açıldı.')
                files.append(target)
            return destination,files
    except BaseException:
        shutil.rmtree(destination,ignore_errors=True)
        raise

def discover(inputs,recursive=True,cancel=None,progress=None,staging=None):
    files=[];warnings=[];origins={};staged=[];seen=set();pending=list(map(Path,inputs));seen_dirs=set()
    try:
        while pending:
            check_cancel(cancel);path=pending.pop(0)
            if path.is_symlink() or (hasattr(path,'is_junction') and path.is_junction()):continue
            path=path.resolve()
            if is_archive(path) and path.suffix.lower()!='.zip':
                from RarArsiv import canonical_volume
                try:path=canonical_volume(path)
                except ValueError as exc:warnings.append(str(exc));continue
            key=str(path).casefold()
            if key in seen:continue
            seen.add(key)
            if path.is_dir():
                if key in seen_dirs:continue
                seen_dirs.add(key)
                try:
                    for child in sorted(path.iterdir(),key=lambda p:p.name.casefold()):
                        if not child.is_dir() or recursive:pending.append(child)
                except OSError as exc:warnings.append(str(path)+': '+str(exc))
            elif is_archive(path) and path.is_file():
                try:
                    if path.suffix.lower()=='.zip':folder,extracted=extract_zip(path,staging,cancel,progress)
                    else:
                        from RarArsiv import extract_rar
                        folder,extracted=extract_rar(path,staging,cancel,progress)
                    staged.append(folder)
                    for item in extracted:files.append(item);origins[str(item)]=dict(zip=str(path),base=str(path.parent),relative=str(item.relative_to(folder)),staging=str(folder))
                except Cancelled:raise
                except (OSError,ValueError,zipfile.BadZipFile,RuntimeError) as exc:warnings.append(path.name+': '+str(exc))
            elif path.is_file() and path.suffix.lower() in SUPPORTED:
                if not re.fullmatch(r'\..+\.[0-9a-f]{12}\.(?:temp|failed)\.mkv',path.name,re.I):files.append(path)
            elif not path.exists():warnings.append(str(path)+': bulunamadı')
        return dict(paths=files,warnings=warnings,origins=origins,staged=staged,cancelled=False)
    except Cancelled:
        # Delete only newly created private staging directories, never user inputs.
        for folder in staged:shutil.rmtree(folder,ignore_errors=True)
        return dict(paths=[],warnings=warnings,origins={},staged=[],cancelled=True)

def cleanup_unused_staging(owner):
    roots=list(getattr(owner,'import_staged',[]));referenced=[]
    for page in (getattr(owner,'naming',None),getattr(owner,'archive',None)):
        referenced.extend(row.get('path') for row in getattr(page,'rows',[]) if row.get('path'))
    referenced.extend(job.get('path') for job in getattr(getattr(owner,'mkv',None),'jobs',[]) if job.get('path'))
    studio=getattr(owner,'studio',None)
    referenced.extend(getattr(studio,'inputs',[]))
    if getattr(studio,'path',None):referenced.append(studio.path)
    referenced.extend(getattr(review,'path',None) for review in getattr(getattr(owner,'review',None),'reviews',[]))
    pairing=getattr(owner,'pairing',None)
    referenced.extend(getattr(pairing,'videos',[]))
    referenced.extend(getattr(pairing,'subtitles',[]))
    paths=[]
    for value in referenced:
        if value:
            try:paths.append(Path(value).resolve())
            except (OSError,TypeError,ValueError):pass
    remaining=[]
    for value in roots:
        root=Path(value).resolve()
        if not root.is_dir():continue
        if any(path==root or root in path.parents for path in paths):
            remaining.append(root)
            continue
        shutil.rmtree(root)
    owner.import_staged=remaining
    parents={Path(value).resolve().parent for value in roots}
    for parent in parents:
        try:parent.rmdir()
        except OSError:pass
    return len(roots)-len(remaining)

def name_data(path,kind='Dizi'):
    # Read file names without launching ffprobe; technical analysis is explicit.
    path=Path(path)
    return metadata(path.parent/'__name_only__'/(path.stem+'.srt'),kind)

def enrich(paths,cancel=None,progress=None,known=None,origins=None):
    """Resolve each series once. Never guess between different identities."""
    from KolayAdlandirici import search_series,fetch_tvmaze,season_dates
    result={};cache={};known=known or {};origins=origins or {}
    for path in paths:
        check_cancel(cancel);path=Path(path)
        if path.suffix.lower() not in VIDEO:continue
        try:
            data=name_data(path)
            if not data.get('number'):
                # Common 1x02 spelling is normalized once for the shared parser.
                stem=re.sub(r'(?i)(?<!\w)(\d{1,2})x(\d{1,3})(?!\d)',lambda m:f'S{int(m[1]):02}E{int(m[2]):02}',path.stem)
                data=name_data(path.with_name(stem+path.suffix))
            if not data.get('number') or not data.get('title'):
                origin=origins.get(str(path),{})
                if origin.get('zip'):
                    from RarArsiv import archive_stem
                    archive_data=name_data(Path(origin['zip']).with_name(archive_stem(origin['zip'])+'.mkv'))
                    episode=re.match(r'(?i)^(?:E|EP|Episode[ ._-]*)?(\d{1,3})(?=[ ._-]|$)',path.stem)
                    season=next((m for part in reversed(path.parent.parts) if (m:=re.search(r'(?i)(?:^|[ ._-])(?:S|Season[ ._-]*|Sezon[ ._-]*)(\d{1,2})(?=$|[ ._()–-])',part))),None)
                    if episode:
                        data.update(title=archive_data['title'],year=archive_data['year'],season=season.group(1) if season else archive_data.get('season') or '1',number=episode.group(1))
            title=data.get('title','');year=data.get('year','');key=title.casefold()+'|'+year
            if not data.get('number'):raise ValueError('Sezon/bölüm kimliği bulunamadı; bilgileri elle doğrulayın.')
            if progress:progress('Dizi ve bölüm adları bulunuyor: '+title)
            if key not in cache:
                candidates=search_series(title)
                if year:candidates=[s for s in candidates if str(s.get('premiered') or '')[:4]==year]
                chosen=known.get(key)
                if chosen is None and len(candidates)==1:chosen=candidates[0]
                if chosen is None:
                    cache[key]=dict(candidates=candidates,error='Doğru diziyi seçin.' if candidates else 'Dizi bulunamadı; adı/yılı doğrulayın.')
                else:
                    show=fetch_tvmaze(f"https://api.tvmaze.com/shows/{int(chosen['id'])}")
                    seasons=fetch_tvmaze(f"https://api.tvmaze.com/shows/{int(chosen['id'])}/seasons")
                    episodes=fetch_tvmaze(f"https://api.tvmaze.com/shows/{int(chosen['id'])}/episodes?specials=1")
                    regular=[s for s in seasons if (s.get('number') or 0)>0]
                    single=show.get('type','').casefold() in ('miniseries','mini-series') or (show.get('status')=='Ended' and len(regular)==1)
                    category='Animasyon' if show.get('type')=='Animation' or 'Animation' in show.get('genres',[]) else 'Belgesel' if show.get('type')=='Documentary' or 'Documentary' in show.get('genres',[]) else 'Mini dizi / tamamlanmış tek sezon' if single else 'Devam eden dizi' if show.get('status')=='Running' else 'Çok sezonlu dizi'
                    cache[key]=dict(show=show,seasons=seasons,episodes=episodes,season_dates=season_dates(seasons,episodes),single=single,category=category)
            info=cache[key];entry=dict(data=data,key=key,**info)
            if 'show' in info:
                show=info['show'];first=str(show.get('premiered') or '')[:4];last=str(show.get('ended') or '')[:4]
                data.update(title=show['name'],year=first,start_year=first,end_year=last)
                season=int(data['season']);number=int(data['number']);end=int(data.get('number_last') or number)
                data.update(info['season_dates'].get(season,dict(season_first='',season_last='')))
                names=[next((e.get('name') for e in info['episodes'] if e.get('season')==season and e.get('number')==n),None) for n in range(number,end+1)]
                if not all(names):entry['error']='Bölüm adı serviste bulunamadı; elle tamamlayın.'
                else:data['episode_title']=' + '.join(names)
                if not first:entry['error']='Yapım yılı bulunamadı; elle tamamlayın.'
            result[str(path)]=entry
        except Cancelled:raise
        except Exception as exc:result[str(path)]=dict(data=locals().get('data',{}),error=str(exc),key=locals().get('key',''),candidates=[])
    return result
