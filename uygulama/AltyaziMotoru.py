"""Strict SRT reading, diagnostics and non-overwriting versioned export."""
import os
import re
from pathlib import Path

def millis(value):
    match=re.fullmatch(r'(\d{2,3}):([0-5]\d):([0-5]\d)[,.](\d{3})',value.strip())
    if not match: raise ValueError('Zaman biçimi: 00:00:00,000')
    h,m,s,ms=map(int,match.groups()); return ((h*60+m)*60+s)*1000+ms

def stamp(value):
    h,rem=divmod(value,3600000); m,rem=divmod(rem,60000); s,ms=divmod(rem,1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def read_srt(path):
    raw=Path(path).read_bytes()
    from SrtBicimi import decode
    text,_=decode(raw)
    text=text.replace('\r\n','\n').replace('\r','\n').strip(); cues=[]; seen_numbers=set()
    for block in re.split(r'\n\s*\n',text):
        lines=block.splitlines()
        if len(lines)<2:
            raise ValueError('SRT bloğunda sıra numarası veya zaman satırı eksik; kaynak dosya değiştirilmedi.')
        number_text=lines[0].strip()
        if not number_text.isdigit() or int(number_text)<1:
            raise ValueError('SRT sıra numarası geçersiz; kaynak dosya değiştirilmedi.')
        number=int(number_text)
        if number in seen_numbers:
            raise ValueError(f'SRT sıra numarası yineleniyor: {number}; kaynak dosya değiştirilmedi.')
        seen_numbers.add(number)
        if '-->' not in lines[1]:
            raise ValueError('SRT zaman satırı eksik veya geçersiz; kaynak dosya değiştirilmedi.')
        if len(lines)<3:
            raise ValueError(f'SRT bloğunun metni boş (sıra {number}); dosya sessizce atlanmadı.')
        time=lines[1].split('-->')
        if len(time)!=2: raise ValueError(f'SRT zaman satırı geçersiz (sıra {number}); kaynak dosya değiştirilmedi.')
        try:
            start,end=millis(time[0]),millis(time[1])
        except ValueError:
            raise ValueError(f'SRT zaman kodu geçersiz (sıra {number}); kaynak dosya değiştirilmedi.') from None
        body='\n'.join(lines[2:]).strip()
        if end<=start: raise ValueError(f'SRT bitiş zamanı başlangıçtan büyük olmalı (sıra {number}).')
        if not body: raise ValueError(f'SRT bloğunun metni boş (sıra {number}); dosya sessizce atlanmadı.')
        cues.append(dict(start=start,end=end,text=body))
    if not cues: raise ValueError('SRT içinde satır bulunamadı')
    return raw,cues

def cps(cue):
    text=re.sub(r'<[^>]*>','',cue['text']).replace('\n','')
    return len(text)/max(.001,(cue['end']-cue['start'])/1000)

def issues(cues):
    found={}; max_end=-1; max_index=-1
    for i,cue in enumerate(cues):
        warnings=[]
        if cue['start']<max_end:
            warnings.append('Zaman çakışması')
            found.setdefault(max_index,[])
            if 'Zaman çakışması' not in found[max_index]: found[max_index].append('Zaman çakışması')
        if cue['end']>max_end: max_end=cue['end']; max_index=i
        if i and cue['start']<cues[i-1]['start']: warnings.append('Sıra dışı zaman')
        if cps(cue)>20: warnings.append('Hızlı okuma')
        if len(cue['text'].splitlines())>2 or any(len(line)>42 for line in cue['text'].splitlines()): warnings.append('Uzun satır')
        if i and re.sub(r'\s+',' ',cue['text']).strip()==re.sub(r'\s+',' ',cues[i-1]['text']).strip() and cue['start']-cues[i-1]['end']<2000: warnings.append('Tekrarlanan metin')
        if warnings: found.setdefault(i,[]).extend(warnings)
    return found

def save_srt(source,raw,cues):
    from AltyaziAraclari import validate_cues
    source=Path(source)
    if source.read_bytes()!=raw: raise ValueError('Kaynak dosya değişti; yeniden açın.')
    validate_cues(cues)
    text='\r\n\r\n'.join(f"{i+1}\r\n{stamp(c['start'])} --> {stamp(c['end'])}\r\n{c['text'].replace(chr(13),'').replace(chr(10),chr(13)+chr(10))}" for i,c in enumerate(cues))+'\r\n'
    for version in range(1,100000):
        target=source.with_name(source.stem+f'.MediAsist.v{version}.srt')
        from GuvenliDosya import exclusive_write
        try:exclusive_write(target,text.encode('utf-8-sig'))
        except FileExistsError:continue
        return target
    raise ValueError('Yeni sürüm adı bulunamadı')

def save_srt_in_place(source, raw, cues):
    """Atomically update the opened SRT; no numbered copies are left behind."""
    import tempfile
    from SrtBicimi import decode
    from AltyaziAraclari import validate_cues
    source = Path(source)
    if source.is_symlink() or not source.is_file():
        raise ValueError("Kaynak normal bir SRT dosyası olmalı.")
    if source.read_bytes() != raw:
        raise ValueError("Kaynak SRT başka bir işlemde değişti; üzerine yazılmadı.")
    validate_cues(cues)
    _text, encoding = decode(raw)
    newline = "\r\n" if b"\r\n" in raw else "\n"
    rendered = (newline * 2).join(
        f"{i+1}{newline}{stamp(c['start'])} --> {stamp(c['end'])}{newline}"
        + c["text"].replace("\r", "").replace("\n", newline)
        for i, c in enumerate(cues)
    ) + newline
    try:
        payload = rendered.encode(encoding)
    except UnicodeEncodeError:
        raise ValueError("Metin özgün SRT kodlamasında yazılamıyor; dosya değiştirilmedi.")
    handle = None
    temp = None
    try:
        fd, name = tempfile.mkstemp(prefix=".mediasist-", suffix=".tmp", dir=source.parent)
        temp = Path(name)
        handle = os.fdopen(fd, "wb")
        with handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        handle = None
        os.chmod(temp, source.stat().st_mode)
        if source.read_bytes() != raw:
            raise ValueError("Kaynak SRT bu sırada değişti; üzerine yazılmadı.")
        os.replace(temp, source)
        temp = None
        return payload
    finally:
        if handle is not None:
            handle.close()
        if temp is not None:
            temp.unlink(missing_ok=True)
