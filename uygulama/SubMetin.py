"""Read text SUB formats into guarded, separate SRT working copies."""
from fractions import Fraction
from pathlib import Path
import re
import tempfile
from SrtBicimi import decode
from AltyaziMotoru import stamp
from AltyaziAraclari import validate_cues
from GuvenliDosya import exclusive_write

class FPSRequired(ValueError):
    pass

class BitmapSub(ValueError):
    pass

class VideoFPSUnclear(Exception):
    pass


def fps_value(value):
    aliases={'23.976':'24000/1001','29.97':'30000/1001','59.94':'60000/1001'}
    value=str(value).strip().replace(',','.');value=aliases.get(value,value)
    try:rate=Fraction(value)
    except (ValueError,ZeroDivisionError):raise ValueError('Geçerli bir FPS girin.')
    if not 0<rate<=240:raise ValueError('FPS 0’dan büyük ve en fazla 240 olmalı.')
    return rate


def micro_text(value):
    result=[]
    for line in value.split('|'):
        flags=[]
        while True:
            match=re.match(r'\{[yY]:([ibusIBUS]+)\}',line)
            if not match:break
            flags.extend(match[1].lower());line=line[match.end():]
        for flag in reversed(list(dict.fromkeys(flags))):
            line='<'+flag+'>'+line+'</'+flag+'>'
        result.append(line)
    return '\n'.join(result)


def clock(value):
    match=re.fullmatch(r'(\d{1,3}):([0-5]\d):([0-5]\d)[.,](\d{1,3})',value.strip())
    if not match:raise ValueError('SUB zaman satırı geçersiz.')
    h,m,s,ms=match.groups()
    return ((int(h)*60+int(m))*60+int(s))*1000+int(ms.ljust(3,'0'))


def parse_sub(path,fps=None):
    path=Path(path)
    if path.is_symlink() or not path.is_file():raise ValueError('Kaynak normal bir SUB dosyası olmalı.')
    with path.open('rb') as stream:sample=stream.read(65536)
    if sample.startswith(b'\x00\x00\x01\xba') or sample.startswith(b'\x00\x00\x01\xbd'):
        raise BitmapSub('Bu IDX/SUB görüntü altyazısıdır. Metin/SRT için OCR gerekir; kaynak değiştirilmedi.')
    if path.stat().st_size>32*1024*1024:raise ValueError('SUB metin dosyası için beklenenden büyük; görüntü tabanlı olabilir.')
    raw=path.read_bytes();text,_=decode(raw);lines=text.replace('\r\n','\n').replace('\r','\n').strip().splitlines()
    frame=re.compile(r'^\{(\d+)\}\{(\d+)\}(.*)$')
    cues=[]
    if any(frame.match(line.strip()) for line in lines):
        parsed=[];header=None
        for line in lines:
            if not line.strip():continue
            match=frame.fullmatch(line.strip())
            if not match:raise ValueError('MicroDVD SUB içinde tanınmayan satır var; veri atlanmadı.')
            begin,end,body=match.groups();begin,end=int(begin),int(end)
            if begin==end and begin in (0,1) and re.fullmatch(r'\d+(?:\.\d+)?',body.strip()):
                header=fps_value(body.strip());continue
            parsed.append((begin,end,body))
        if fps is None and header is None:raise FPSRequired('MicroDVD SUB kare tabanlıdır. Doğru zamanlama için FPS seçin.')
        rate=fps_value(fps) if fps is not None else header
        for begin,end,body in parsed:
            cues.append(dict(start=round(begin*1000/rate),end=round(end*1000/rate),text=micro_text(body)))
        info=dict(format='MicroDVD',fps=str(rate))
    elif any(re.match(r'^\[\d+\]\[\d+\]',line.strip()) for line in lines):
        for line in lines:
            if not line.strip():continue
            match=re.fullmatch(r'\[(\d+)\]\[(\d+)\](.*)',line.strip())
            if not match:raise ValueError('MPL2 SUB içinde tanınmayan satır var; veri atlanmadı.')
            begin,end,body=match.groups()
            parts=['<i>'+part[1:]+'</i>' if part.startswith('/') else part for part in body.split('|')]
            cues.append(dict(start=int(begin)*100,end=int(end)*100,text='\n'.join(parts)))
        info=dict(format='MPL2',fps=None)
    else:
        time_line=re.compile(r'^(\d{1,3}:[0-5]\d:[0-5]\d[.,]\d{1,3})\s*,\s*(\d{1,3}:[0-5]\d:[0-5]\d[.,]\d{1,3})$')
        current=None;body=[]
        def finish():
            if current is not None:cues.append(dict(start=current[0],end=current[1],text=re.sub(r'\[br\]','\n','\n'.join(body),flags=re.I).strip()))
        for line in lines:
            match=time_line.fullmatch(line.strip())
            if match:
                finish();current=(clock(match[1]),clock(match[2]));body=[]
            elif current is not None:
                if not line.strip():finish();current=None;body=[]
                else:body.append(line)
        finish();info=dict(format='SubViewer',fps=None)
    if not cues:
        if path.with_suffix('.idx').is_file():raise BitmapSub('Bu IDX/SUB görüntü altyazısı olabilir; SRT için OCR gerekir.')
        raise ValueError('Metin SUB biçimi tanınmadı. MicroDVD, MPL2 ve SubViewer desteklenir.')
    validate_cues(cues)
    if path.read_bytes()!=raw:raise ValueError('SUB okuma sırasında değişti; işlem durduruldu.')
    return cues,dict(info,source=str(path.resolve()),baseline=[dict(cue) for cue in cues])


def srt_bytes(cues):
    validate_cues(cues)
    text='\r\n\r\n'.join(str(index)+'\r\n'+stamp(cue['start'])+' --> '+stamp(cue['end'])+'\r\n'+cue['text'].replace('\r','').replace('\n','\r\n') for index,cue in enumerate(cues,1))+'\r\n'
    return text.encode('utf-8-sig')


def working_copy(path,cache_root,fps=None):
    cues,info=parse_sub(path,fps)
    cache_root=Path(cache_root);cache_root.mkdir(parents=True,exist_ok=True)
    folder=tempfile.TemporaryDirectory(prefix='sub-',dir=cache_root)
    target=Path(folder.name)/(Path(path).stem+'.converted.srt')
    try:exclusive_write(target,srt_bytes(cues))
    except BaseException:folder.cleanup();raise
    return folder,target,info


def matching_video_fps(subtitle,preferred=None):
    """Use a unique matching video's stable rational FPS; never guess VFR."""
    import json
    from BilesenYollari import find_tool
    from OtomatikSenkron import command
    from VideoAltyazi import companion_videos
    path=Path(subtitle)
    try:
        with path.open('rb') as handle:sample=handle.read(65536)
        text,_=decode(sample)
        if not re.search(r'(?m)^\s*\{\d+\}\{\d+\}',text):return None
        matches=companion_videos(path)
        chosen=next((video for video in matches if preferred and video.resolve()==Path(preferred).resolve()),None)
        if chosen is None:
            if len(matches)>1:raise VideoFPSUnclear('Birden fazla eş video var; FPS açıkça seçilmeli.')
            if not matches:return None
            chosen=matches[0]
        executable=find_tool('ffprobe')
        if not executable:return None
        raw=command([executable,'-v','error','-select_streams','v:0','-show_entries','stream=avg_frame_rate,r_frame_rate','-of','json',str(chosen.resolve())],None,15)
        data=json.loads(raw);video=data.get('streams',[{}])[0]
        rates=[]
        for key in ('avg_frame_rate','r_frame_rate'):
            try:rate=fps_value(video.get(key,'0'))
            except ValueError:continue
            rates.append(rate)
        if not rates:return None
        if len(rates)==2 and abs(rates[0]-rates[1])/rates[1]>Fraction(1,2000):raise VideoFPSUnclear('Video FPS bilgisi değişken/belirsiz; açık seçim gerekli.')
        return str(rates[0]),chosen.resolve()
    except (OSError,ValueError,RuntimeError,TimeoutError,IndexError):
        return None
