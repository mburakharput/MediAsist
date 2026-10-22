"""Dosya adı kaynak türü; video teknik alanları ffprobe ile salt okunur."""
import json
import re
import shutil
import subprocess
from pathlib import Path

SOURCES = ('BluRay','UHD BluRay','REMUX','BDRemux','UHDRemux','BDRip','BRRip','WEB-DL','WEBRip','WEB','HDRip','HDTV','PDTV','DVDRip','DVDRemux','DVDR','DVD','DVDScr','DSR','TVRip','VHSRip','CAM','HDCAM','HDTS','HDTC','TS','TC','SCR','R5','R6','WP')
ALIASES = {'bluray':'BluRay','bdrip':'BDRip','brrip':'BRRip','webdl':'WEB-DL','webrip':'WEBRip','uhdbluray':'UHD BluRay'}

def source_type(path):
    stem = Path(path).stem
    episode = re.search(r'(?<![A-Za-z0-9])(?:S\d{1,2})?E\d{1,3}(?!\d)',stem,re.I)
    if episode:
        stem = stem[episode.end():]
    else:
        year = re.search(r'(?<!\d)(?:19|20)\d{2}(?!\d)',stem)
        if year:
            stem = stem[year.end():]
    # Without a technical marker, words in the episode title are not source tags.
    technical = re.search(r'(?i)(?<!\w)(?:\d{3,4}p|\d{1,2}bit)(?!\w)',stem)
    if not technical:
        return None
    stem = stem[technical.start():]
    for value in sorted(SOURCES,key=len,reverse=True):
        parts = re.findall(r'[A-Za-z0-9]+',value)
        pattern = r'(?<![A-Za-z0-9])'+r'[. _-]*'.join(map(re.escape,parts))+r'(?![A-Za-z0-9])'
        if re.search(pattern,stem,re.I):
            return value
    return None

def technical_fields(path, rip=None):
    from BilesenYollari import find_tool
    executable = find_tool('ffprobe')
    if not executable:
        raise ValueError('Video bilgi bileşeni eksik; MediaSist paketini yeniden açın.')
    result = subprocess.run([executable,'-v','error','-show_streams','-of','json',str(path)],
        capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=60,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode:
        raise ValueError('Video teknik bilgileri okunamadı; dosya değiştirilmedi.')
    data=json.loads(result.stdout)
    videos=[s for s in data.get('streams',[]) if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic')]
    if not videos:
        raise ValueError('Video parçası bulunamadı.')
    video=next((s for s in videos if s.get('disposition',{}).get('default')),videos[0])
    width,height=int(video.get('width') or 0),int(video.get('height') or 0)
    if not width or not height:
        raise ValueError('Video çözünürlüğü okunamadı.')
    resolution=next((label for w,h,label in ((7680,4320,'4320'),(3840,2160,'2160'),(2560,1440,'1440'),(1920,1080,'1080'),(1280,720,'720')) if width>=w or height>=h),str(height))
    scan='i' if video.get('field_order') in ('tt','bb','tb','bt') else 'p'
    bits=int(video.get('bits_per_raw_sample') or 0)
    pixel=video.get('pix_fmt','')
    if not bits:
        match=re.search(r'(?:p|gray|gbrp)(9|10|12|14|16)(?:le|be)?$',pixel)
        bits=int(match.group(1)) if match else (8 if pixel in ('yuv420p','yuv422p','yuv444p','yuvj420p','yuvj422p','yuvj444p','nv12','nv21','rgb24','bgr24','gray','rgba','bgra') else 0)
    if not bits:
        raise ValueError('Video bit derinliği kesin okunamadı; tahmin edilmedi.')
    codec={'h264':'H264','hevc':'H265','av1':'AV1','mpeg2video':'MPEG2','mpeg4':'MPEG4','vp9':'VP9','vc1':'VC1'}.get(video.get('codec_name'))
    if not codec:
        raise ValueError('Video codec bilgisi desteklenmiyor; dosya değiştirilmedi.')
    fields=[resolution+scan,str(bits)+'bit']
    if rip:
        if rip not in SOURCES:
            raise ValueError('Geçersiz kaynak türü.')
        fields.append(rip.replace(' ','.'))
    audios=[s for s in data.get('streams',[]) if s.get('codec_type')=='audio']
    if audios:
        audio=next((s for s in audios if s.get('disposition',{}).get('default')),audios[0])
        channels=int(audio.get('channels') or 0)
        if not channels:
            raise ValueError('Ses kanal sayısı okunamadı.')
        fields.append(str(channels)+'CH')
    fields.extend({"H264":["x264","AVC"],"H265":["x265","HEVC"]}.get(codec,[codec]))
    return fields


def replace_preview_source(filename,rip):
    if rip is not None and rip not in SOURCES:
        raise ValueError('Geçersiz kaynak türü.')
    sources='|'.join(re.escape(value.replace(' ','.')) for value in sorted(SOURCES,key=len,reverse=True))
    pattern=(r'^(.*\.\d{2,4}[pi]\.\d{1,2}bit)(?:\.(?:'+sources+r'))?'
             r'(\.(?:\d+CH\.)?(?:x264\.AVC|x265\.HEVC|H264|H265|AV1|MPEG2|MPEG4|VP9|VC1)(?:-[^/\\]+)?\.[A-Za-z0-9]+)$')
    match=re.fullmatch(pattern,filename,re.I)
    if not match:
        raise ValueError('Bu önizlemenin kaynak alanı güvenle güncellenemedi; yeniden analiz edin.')
    return match.group(1)+('.'+rip.replace(' ','.') if rip else '')+match.group(2)
