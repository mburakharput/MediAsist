"""Pure, non-mutating subtitle transformations and reviewable diffs."""
import copy
import difflib
import re
import textwrap
from fractions import Fraction
from itertools import zip_longest

MAX_TIME = 1000 * 3600000 - 1

def validate_cues(cues):
    if not cues: raise ValueError('Altyazı listesi boş olamaz.')
    for cue in cues:
        if type(cue.get('start')) is not int or type(cue.get('end')) is not int or not 0<=cue['start']<cue['end']<=MAX_TIME:
            raise ValueError('Zamanlar geçerli ve artan olmalı; negatif veya 1000 saat ve üzeri değer kabul edilmez.')
        text=cue.get('text')
        if not isinstance(text,str) or not text.strip() or '-->' in text or re.search(r'\n[ \t]*\n',text.replace('\r\n','\n')):
            raise ValueError('Metin boş olamaz; zaman kodu veya blok ayıran boş satır içeremez.')
    return cues

def affine(cues,numerator,denominator=1,offset=0):
    scale=Fraction(numerator,denominator)
    if scale<=0:raise ValueError('Zaman ölçeği sıfırdan büyük olmalı.')
    output=copy.deepcopy(cues)
    for cue in output:
        cue['start']=round(cue['start']*scale+offset);cue['end']=round(cue['end']*scale+offset)
    return validate_cues(output)

def two_points(cues,source_first,target_first,source_last,target_last):
    if any(type(t) is not int or t<0 for t in [source_first,target_first,source_last,target_last]):raise ValueError('Referans zamanları negatif olamaz.')
    if source_last<=source_first or target_last<=target_first:raise ValueError('İkinci referans her iki tarafta da ilk referanstan sonra olmalı.')
    scale=Fraction(target_last-target_first,source_last-source_first)
    return affine(cues,scale,offset=target_first-source_first*scale)

def fps_convert(cues,source_fps,target_fps):
    try:
        before,after=Fraction(str(source_fps).strip()),Fraction(str(target_fps).strip())
        if not 1<=before<=240 or not 1<=after<=240:raise ValueError()
    except (ValueError,ZeroDivisionError):raise ValueError('FPS 1–240 aralığında olmalı (örnek: 25 veya 24000/1001).')
    return affine(cues,before/after)

def line_wrap(cues,width=42,indices=None):
    if type(width) is not int or not 15<=width<=100:raise ValueError('Satır uzunluğu 15–100 karakter olmalı.')
    selected=set(range(len(cues))) if indices is None else set(indices)
    output=copy.deepcopy(cues)
    for index,cue in enumerate(output):
        if index not in selected:continue
        text=cue['text']
        # Preserve formatting tags and lyric rows verbatim; never damage markup.
        if re.search(r'<[^>]+>|\{[^}]+\}|[♪♫]',text):continue
        lines=text.splitlines()
        speakers=any(re.match(r'^\s*[-–—]\s*\S',line) for line in lines)
        groups=lines if speakers else [' '.join(lines)]
        wrapped=[]
        for group in groups:
            group=re.sub(r'[ \t]+',' ',group.strip())
            continuation='  ' if re.match(r'^[-–—]\s*\S',group) else ''
            wrapped.extend(textwrap.wrap(group,width=width,break_long_words=False,break_on_hyphens=False,subsequent_indent=continuation) or [group])
        cue['text']='\n'.join(wrapped)
    return validate_cues(output)

def replace_text(cues,search,replacement,case_sensitive=False,whole_word=False,indices=None):
    if not search:raise ValueError('Aranacak metin boş olamaz.')
    selected=set(range(len(cues))) if indices is None else set(indices)
    pattern=re.escape(search)
    if whole_word:pattern=r'(?<!\w)'+pattern+r'(?!\w)'
    expression=re.compile(pattern,0 if case_sensitive else re.IGNORECASE)
    output=copy.deepcopy(cues)
    for index,cue in enumerate(output):
        if index not in selected:continue
        # Replace visible text only, preserving HTML/ASS formatting tags.
        parts=re.split(r'(<[^>]*>|\{[^}]*\})',cue['text'])
        cue['text']=''.join(part if i%2 else expression.sub(lambda match:replacement,part) for i,part in enumerate(parts))
    return validate_cues(output)

def insert_text(cues,start,end,text,gap_ms=0):
    candidate=dict(start=start,end=end,text=text.strip())
    validate_cues([candidate])
    if type(gap_ms) is not int or gap_ms<0:raise ValueError('Boşluk süresi negatif olamaz.')
    if any(start<cue['end']+gap_ms and end>cue['start']-gap_ms for cue in cues):
        raise ValueError('Bu zaman aralığı mevcut bir altyazıyla veya seçilen güvenlik boşluğuyla çakışıyor.')
    output=copy.deepcopy(cues)+[candidate]
    output.sort(key=lambda cue:cue['start'])
    return validate_cues(output)

def differences(before,after):
    def key(cue):return cue['start'],cue['end'],cue['text']
    matcher=difflib.SequenceMatcher(a=[key(c) for c in before],b=[key(c) for c in after],autojunk=False)
    rows=[]
    for operation,a,b,c,d in matcher.get_opcodes():
        if operation=='equal':continue
        for old,new in zip_longest(range(a,b),range(c,d)):
            rows.append((old,new,before[old] if old is not None else None,after[new] if new is not None else None))
    return rows
