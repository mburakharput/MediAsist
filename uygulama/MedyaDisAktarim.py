"""Read-only media extraction, selected-track merging and precise clip export."""
import json
from pathlib import Path
import tempfile
from BilesenYollari import find_tool
from GuvenliDosya import check_cancel, publish
from OtomatikSenkron import command

TEXT_SUBTITLES={'subrip','ass','ssa','webvtt','mov_text','text'}
FORMATS={
 'audio':{
    'MP3':('mp3',['-c:a','libmp3lame','-b:a','192k'],'mp3'),
    'WAV':('wav',['-c:a','pcm_s16le'],'wav'),
    'FLAC':('flac',['-c:a','flac'],'flac'),
    'AAC / M4A':('m4a',['-c:a','aac','-b:a','192k'],'ipod'),
    'Özgün ses':('mka',['-c:a','copy'],'matroska')},
 'video':{
    'MP4':('mp4',['-c:v','libx264','-preset','medium','-crf','20','-pix_fmt','yuv420p'],'mp4'),
    'Özgün görüntü':('mkv',['-c:v','copy'],'matroska')},
 'subtitle':{
    'SRT':('srt',['-c:s','srt'],'srt'),
    'ASS':('ass',['-c:s','ass'],'ass'),
    'WebVTT':('vtt',['-c:s','webvtt'],'webvtt'),
    'Özgün altyazı':('mks',['-c:s','copy'],'matroska')}}
CLIPS={
 'MP4':('mp4',['-c:v','libx264','-preset','medium','-crf','20','-pix_fmt','yuv420p','-c:a','aac'],'mp4'),
 'MKV':('mkv',['-c:v','libx264','-preset','medium','-crf','20','-pix_fmt','yuv420p','-c:a','aac'],'matroska'),
 'WebM':('webm',['-c:v','libvpx-vp9','-crf','30','-b:v','0','-c:a','libopus'],'webm')}


def source_file(value):
    path=Path(value)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Kaynak normal bir medya dosyası olmalı.')
    return path.resolve()


def fingerprint(path):
    stat=path.stat()
    return stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns


def tool(name):
    executable=find_tool(name)
    if not executable:
        raise FileNotFoundError('Medya bileşeni eksik: '+name+'. Bileşenler ekranını kontrol edin.')
    return executable


def probe(path,cancel=None):
    path=source_file(path)
    raw=command([tool('ffprobe'),'-v','error','-show_entries',
                 'stream=index,codec_type,codec_name:stream_tags=language,title:format=duration',
                 '-of','json',str(path)],cancel,120)
    data=json.loads(raw)
    streams=data.get('streams')
    if not isinstance(streams,list):
        raise ValueError('Medya parçaları okunamadı.')
    return data


def stream(data,index):
    if type(index) is not int:
        raise ValueError('Geçerli bir parça seçin.')
    matches=[s for s in data['streams'] if s.get('index')==index]
    if len(matches)!=1:
        raise ValueError('Seçili parça dosyada bulunamadı.')
    return matches[0]


def output_file(value,suffix,sources):
    target=Path(value).absolute()
    if target.suffix.lower()!='.'+suffix:
        raise ValueError('Çıktı uzantısı .'+suffix+' olmalı.')
    if target.exists() or target.is_symlink():
        raise FileExistsError('Çıktı zaten var; farklı bir dosya adı seçin.')
    if not target.parent.is_dir():
        raise ValueError('Çıktı klasörü bulunamadı.')
    if str(target.resolve()).casefold() in {str(p.resolve()).casefold() for p in sources}:
        raise ValueError('Kaynak dosyanın üzerine çıktı yazılamaz.')
    return target


def render(sources,target,suffix,arguments,muxer,expected,cancel=None,progress=None):
    sources=list(dict.fromkeys(source_file(p) for p in sources))
    target=output_file(target,suffix,sources)
    before={path:fingerprint(path) for path in sources}
    check_cancel(cancel)
    if progress:progress('Yeni çıktı hazırlanıyor: '+target.name)
    with tempfile.TemporaryDirectory(prefix='.MediAsist-export-',dir=target.parent) as folder:
        staged=Path(folder)/('output.'+suffix)
        command([tool('ffmpeg'),'-nostdin','-v','error','-n',*arguments,'-f',muxer,str(staged)],cancel,7200)
        check_cancel(cancel)
        if not staged.is_file() or staged.stat().st_size==0:
            raise ValueError('Medya çıktısı boş; dosya yayımlanmadı.')
        actual=probe(staged,cancel)['streams']
        actual_kinds=sorted(s.get('codec_type') for s in actual if s.get('codec_type') in {'audio','video','subtitle'})
        if actual_kinds!=sorted(expected):
            raise ValueError('Çıktı parçaları seçilen planla uyuşmuyor; dosya yayımlanmadı.')
        for path,state in before.items():
            if fingerprint(path)!=state:
                raise ValueError('Kaynak işlem sırasında değişti; çıktı yayımlanmadı.')
        with staged.open('rb+') as handle:
            import os
            os.fsync(handle.fileno())
        check_cancel(cancel)
        publish(staged,target)
    return target


def extract(path,index,format_name,target,cancel=None,progress=None):
    path=source_file(path);data=probe(path,cancel);selected=stream(data,index)
    kind=selected.get('codec_type')
    choices=FORMATS.get(kind,{})
    if format_name not in choices:
        raise ValueError('Seçilen parça için geçersiz çıktı biçimi.')
    if kind=='subtitle' and format_name!='Özgün altyazı' and selected.get('codec_name') not in TEXT_SUBTITLES:
        raise ValueError('Bu altyazı görüntü tabanlı. SRT dönüşümü için OCR gerekir; özgün altyazı biçimini seçin.')
    suffix,codec,muxer=choices[format_name]
    args=['-i',str(path),'-map','0:'+str(index),'-map_metadata','-1',*codec]
    return render([path],target,suffix,args,muxer,[kind],cancel,progress)


def merge(selections,target,cancel=None,progress=None):
    if not selections:
        raise ValueError('Birleştirilecek en az bir parça seçin.')
    sources=[];maps=[];expected=[];seen=set()
    for value,index in selections:
        path=source_file(value);key=(str(path).casefold(),index)
        if key in seen:
            raise ValueError('Aynı parça birden fazla seçildi.')
        seen.add(key)
        if path not in sources:sources.append(path)
        selected=stream(probe(path,cancel),index);kind=selected.get('codec_type')
        if kind not in {'video','audio','subtitle'}:
            raise ValueError('Yalnız ses, görüntü ve altyazı parçaları birleştirilebilir.')
        maps+=['-map',str(sources.index(path))+':'+str(index)];expected.append(kind)
    args=[]
    for source in sources:args+=['-i',str(source)]
    args+=maps+['-map_metadata','0','-map_chapters','0','-c','copy']
    return render(sources,target,'mkv',args,'matroska',expected,cancel,progress)


def clip(path,start_ms,end_ms,format_name,target,cancel=None,progress=None):
    if type(start_ms) is not int or type(end_ms) is not int or not 0<=start_ms<end_ms:
        raise ValueError('Bitiş zamanı başlangıçtan sonra olmalı.')
    if format_name not in CLIPS:
        raise ValueError('Geçersiz kesit biçimi.')
    path=source_file(path);data=probe(path,cancel)
    try:duration=float(data['format']['duration'])*1000
    except (KeyError,TypeError,ValueError):raise ValueError('Video süresi doğrulanamadı.')
    import math
    if not math.isfinite(duration) or duration<=0:raise ValueError('Geçersiz video süresi.')
    if end_ms>duration:
        raise ValueError('Bitiş zamanı videonun süresini aşıyor.')
    kinds={s.get('codec_type') for s in data['streams']}
    if 'video' not in kinds:raise ValueError('Kesit almak için görüntü içeren bir dosya seçin.')
    suffix,codec,muxer=CLIPS[format_name]
    args=['-ss',str(start_ms/1000),'-i',str(path),'-t',str((end_ms-start_ms)/1000),
          '-map','0:v:0','-map','0:a:0?','-sn','-dn','-map_metadata','-1',*codec]
    expected=['video']+(['audio'] if 'audio' in kinds else [])
    return render([path],target,suffix,args,muxer,expected,cancel,progress)
