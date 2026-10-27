"""Read-only sibling video lookup and temporary embedded subtitle inspection."""
import json
from pathlib import Path
import tempfile
from BilesenYollari import find_tool
from OtomatikSenkron import command
from GuvenliDosya import check_cancel
from IceriAktarma import VIDEO

TEXT_CODECS={'subrip','ass','ssa','mov_text','webvtt','text'}
TAGS={'tr','tur','en','eng','de','deu','ger','fr','fra','fre','es','spa','it','ita','ja','jpn','ru','rus','ar','ara','az','aze','pt','por','ko','kor','zh','chi','zho','forced','sdh','cc','hi','default'}


def companion_videos(subtitle):
    subtitle=Path(subtitle)
    if not subtitle.is_file():return []
    videos=[p for p in subtitle.parent.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in VIDEO]
    exact=[p for p in videos if p.stem.casefold()==subtitle.stem.casefold()]
    if exact:return sorted(exact,key=lambda p:p.name.casefold())
    matches=[]
    for video in videos:
        stem=video.stem.casefold();name=subtitle.stem.casefold()
        if name.startswith(stem+'.') and set(name[len(stem)+1:].split('.'))<=TAGS:
            matches.append(video)
    if not matches:return []
    longest=max(len(p.stem) for p in matches)
    return sorted([p for p in matches if len(p.stem)==longest],key=lambda p:p.name.casefold())


def subtitle_tracks(video,cancel=None):
    executable=find_tool('ffprobe')
    if not executable:raise FileNotFoundError('Gömülü altyazılar için FFprobe bileşeni gerekli.')
    raw=command([executable,'-v','error','-select_streams','s','-show_entries',
                 'stream=index,codec_name:stream_tags=language,title','-of','json',str(Path(video).resolve())],cancel,120)
    data=json.loads(raw);result=[]
    for item in data.get('streams',[]):
        if type(item.get('index')) is not int or item['index']<0:continue
        result.append(dict(item,text_supported=item.get('codec_name') in TEXT_CODECS))
    return result


def extract_working_copy(video,track,cache_root,cancel=None):
    video=Path(video)
    if video.is_symlink() or not video.is_file():raise ValueError('Kaynak video bulunamadı.')
    if not track.get('text_supported') or track.get('codec_name') not in TEXT_CODECS:
        raise ValueError('Bu iz görüntü tabanlıdır; metin incelemesi için OCR gerekir.')
    if type(track.get('index')) is not int or track['index']<0:raise ValueError('Geçersiz altyazı izi.')
    executable=find_tool('ffmpeg')
    if not executable:raise FileNotFoundError('Gömülü altyazılar için FFmpeg bileşeni gerekli.')
    before=video.stat();fingerprint=(before.st_size,before.st_mtime_ns,before.st_ctime_ns)
    cache_root=Path(cache_root);cache_root.mkdir(parents=True,exist_ok=True)
    folder=tempfile.TemporaryDirectory(prefix='embedded-',dir=cache_root)
    target=Path(folder.name)/(video.stem+'.track-'+str(track['index'])+'.srt')
    try:
        check_cancel(cancel)
        command([executable,'-nostdin','-v','error','-n','-i',str(video.resolve()),'-map','0:'+str(track['index']),'-c:s','srt','-f','srt',str(target)],cancel,600)
        check_cancel(cancel)
        after=video.stat()
        if (after.st_size,after.st_mtime_ns,after.st_ctime_ns)!=fingerprint:raise ValueError('Video işlem sırasında değişti.')
        from AltyaziMotoru import read_srt
        read_srt(target)
        return folder,target
    except BaseException:
        folder.cleanup()
        raise


def technical_summary(data):
    import math
    from fractions import Fraction
    streams=data.get('streams',[])
    video=next((s for s in streams if s.get('codec_type')=='video'),{})
    audio=[s for s in streams if s.get('codec_type')=='audio']
    parts=[]
    width,height=video.get('width'),video.get('height')
    if type(width) is int and type(height) is int and width>0 and height>0:parts.append(str(width)+'×'+str(height))
    codec=video.get('codec_name')
    if codec:parts.append({'h264':'H.264','hevc':'HEVC'}.get(codec,codec.upper()))
    try:
        rate=float(Fraction(video.get('avg_frame_rate','0')))
        if math.isfinite(rate) and 0<rate<=1000:parts.append(f'{rate:.2f}'.rstrip('0').rstrip('.')+' fps')
    except (ValueError,ZeroDivisionError,TypeError):pass
    if audio:
        first=audio[0];description=str(first.get('codec_name','')).upper()
        if type(first.get('channels')) is int:description+=' '+str(first['channels'])+' kanal'
        if description.strip():parts.append(description.strip())
        if len(audio)>1:parts.append(str(len(audio))+' ses izi')
    format_info=data.get('format',{})
    try:
        duration=float(format_info.get('duration',0))
        if math.isfinite(duration) and duration>0:
            seconds=int(duration);parts.append((str(seconds//3600)+':' if seconds>=3600 else '')+f'{seconds//60%60:02}:{seconds%60:02}')
    except (TypeError,ValueError):pass
    try:
        size=int(format_info.get('size',0))
        if size>0:parts.append(f'{size/(1024**3):.2f} GB' if size>=1024**3 else f'{size/(1024**2):.1f} MB')
    except (TypeError,ValueError):pass
    return ' · '.join(parts)


def video_details(video,cancel=None):
    executable=find_tool('ffprobe')
    if not executable:raise FileNotFoundError('Video bilgileri için FFprobe bileşeni gerekli.')
    raw=command([executable,'-v','error','-show_entries',
                 'stream=index,codec_type,codec_name,width,height,avg_frame_rate,channels,sample_rate:stream_tags=language,title:format=duration,size',
                 '-of','json',str(Path(video).resolve())],cancel,120)
    data=json.loads(raw)
    tracks=[dict(item,text_supported=item.get('codec_name') in TEXT_CODECS) for item in data.get('streams',[])
            if item.get('codec_type')=='subtitle' and type(item.get('index')) is int and item['index']>=0]
    return dict(tracks=tracks,summary=technical_summary(data))
