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
    if raw.startswith((b'\xff\xfe',b'\xfe\xff')): text=raw.decode('utf-16')
    else:
        try: text=raw.decode('utf-8-sig')
        except UnicodeDecodeError: raise ValueError('SRT UTF-8 veya BOM içeren UTF-16 olmalı; kodlama otomatik tahmin edilmedi.')
    text=text.replace('\r\n','\n').replace('\r','\n').strip(); cues=[]
    for block in re.split(r'\n\s*\n',text):
        lines=block.splitlines()
        if len(lines)<3 or not lines[0].strip().isdigit() or '-->' not in lines[1]: raise ValueError('Geçersiz SRT bloğu; kaynak dosya değiştirilmedi.')
        time=lines[1].split('-->')
        if len(time)!=2: raise ValueError('Geçersiz zaman satırı')
        start,end=millis(time[0]),millis(time[1]); body='\n'.join(lines[2:]).strip()
        if end<=start or not body: raise ValueError('Bitiş başlangıçtan büyük olmalı ve metin boş olmamalı.')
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
        try: handle=target.open('xb')
        except FileExistsError: continue
        with handle: handle.write(text.encode('utf-8-sig')); handle.flush(); os.fsync(handle.fileno())
        return target
    raise ValueError('Yeni sürüm adı bulunamadı')
