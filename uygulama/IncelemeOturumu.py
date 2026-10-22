"""SRT kaynağını doğrulayarak kararları ve inceleme konumunu geri yükle."""
import hashlib
import json
import os
import re
import tempfile
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from OnarmaOnizleme import Review, Proposal, flat

BASE = Path(__file__).resolve().parent

def ruleset_id():
    digest = hashlib.sha256()
    for name in ('OnarmaOnizleme.py', 'IslemUyarlari.py', 'SrtBicimi.py', 'Sozluk/tdk_dogrulanmis_sapka.json', 'Sozluk/tdk_sozcuk_dizini.json'):
        digest.update((BASE/name).read_bytes())
    return digest.hexdigest()

RULESET = ruleset_id()

@dataclass
class Session:
    reviews: list
    cursor: object = None
    draft: str = ''
    visited: list = field(default_factory=list)
    finished: bool = False
    legacy: bool = False
    warnings: list = field(default_factory=list)

def new_session_path(folder):
    return Path(folder)/('Inceleme_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:8] + '.inceleme.json')

def save_session(path, reviews, cursor=None, draft='', visited=None, finished=False):
    if not reviews:
        raise ValueError('Kaydedilecek inceleme yok.')
    payload = {'kind':'dizi_inceleme_oturumu', 'version':1, 'ruleset':RULESET,
               'saved_at':datetime.now().isoformat(timespec='seconds'), 'cursor':cursor,
               'draft':draft, 'visited':visited or [], 'finished':bool(finished),
               'reviews':[{'source':str(review.path), 'sha256':hashlib.sha256(review.raw).hexdigest(),
                           'proposals':[asdict(p) for p in review.proposals]} for review in reviews]}
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode('utf-8')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.'+path.stem+'_', suffix='.tmp', delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path

def _source(record, resolver):
    path = Path(record['source'])
    if path.suffix.lower() != '.srt':
        raise ValueError('Oturumdaki kaynak bir SRT dosyası olmalı.')
    if not path.is_file() and resolver is not None:
        selected = resolver(path)
        if not selected:
            raise ValueError('Kaynak SRT seçilmedi; mevcut inceleme değiştirilmedi.')
        path = Path(selected)
    if not path.is_file():
        raise ValueError('Kaynak SRT bulunamadı: ' + str(path))
    review = Review.load(path)
    if hashlib.sha256(review.raw).hexdigest() != record['sha256']:
        raise ValueError('Kaynak SRT değişmiş veya farklı dosya seçilmiş. Eski kararlar uygulanmadı: ' + path.name)
    return review

def _proposal(record, review):
    fields = {'cue','category','phrase','choices','start','end','decision','replacement','note'}
    if not isinstance(record, dict) or set(record) != fields:
        raise ValueError('İnceleme önerisi eksik veya bozuk.')
    p = Proposal(**record)
    if type(p.cue) is not int or not 0 <= p.cue < len(review.cues):
        raise ValueError('Geçersiz blok konumu.')
    if type(p.start) is not int or type(p.end) is not int or not (
            (p.start == p.end == -1) or (0 <= p.start <= p.end <= len(review.cues[p.cue].text))):
        raise ValueError('Geçersiz öneri aralığı.')
    if not all(isinstance(value,str) for value in (p.category,p.phrase,p.replacement,p.note)):
        raise ValueError('Geçersiz öneri metni.')
    if not isinstance(p.choices,list) or not all(isinstance(c,str) for c in p.choices):
        raise ValueError('Geçersiz öneri seçenekleri.')
    if p.decision not in ('Kabul','Reddet','Beklet','Otomatik'):
        raise ValueError('Geçersiz inceleme kararı.')
    if p.start >= 0 and review.cues[p.cue].text[p.start:p.end] != p.phrase:
        raise ValueError('Öneri aralığı kaynak metinle eşleşmiyor.')
    return p

def _point(point, reviews):
    return (isinstance(point,list) and len(point)==2 and all(type(x) is int for x in point)
            and 0 <= point[0] < len(reviews) and 0 <= point[1] < len(reviews[point[0]].proposals))

def load_session(path, resolver=None):
    path = Path(path)
    if path.stat().st_size > 50*1024*1024:
        raise ValueError('İnceleme dosyası beklenenden büyük.')
    payload = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(payload,dict):
        raise ValueError('Geçersiz inceleme dosyası.')
    if 'kararlar' in payload and 'kaynak' in payload:
        return _legacy(payload,resolver)
    if payload.get('kind') != 'dizi_inceleme_oturumu' or payload.get('version') != 1:
        raise ValueError('Bu dosya desteklenen bir inceleme oturumu değil.')
    if payload.get('ruleset') != RULESET:
        raise ValueError('İnceleme farklı düzeltme kurallarıyla kaydedilmiş. Kaynak SRT’yi yeniden denetleyin; eski kararlar otomatik uygulanmadı.')
    entries = payload.get('reviews')
    if not isinstance(entries,list) or not entries:
        raise ValueError('Oturumda SRT kaydı yok.')
    reviews = []
    for entry in entries:
        review = _source(entry,resolver)
        records = entry.get('proposals')
        if not isinstance(records,list):
            raise ValueError('Öneri listesi eksik.')
        expected = [asdict(p) for p in review.proposals if p.decision == 'Otomatik']
        saved = [_proposal(record,review) for record in records]
        if [asdict(p) for p in saved if p.decision == 'Otomatik'] != expected:
            raise ValueError('Otomatik düzeltme kayıtları güncel kurallarla eşleşmiyor.')
        seen = set()
        for p in saved:
            key = (p.cue,p.category,p.phrase,p.start,p.end,tuple(p.choices))
            if key in seen:
                raise ValueError('Oturumda yinelenen öneri var.')
            seen.add(key)
        review.proposals = saved
        accepted = [p for p in saved if p.decision == 'Kabul']
        for p in accepted:
            p.decision = 'Beklet'
        for p in accepted:
            review.decide(p,'Kabul',p.replacement)
        reviews.append(review)
    cursor = payload.get('cursor')
    if cursor is not None and not _point(cursor,reviews):
        raise ValueError('Son inceleme konumu geçersiz.')
    draft = payload.get('draft','')
    visited = payload.get('visited',[])
    if not isinstance(draft,str) or not isinstance(visited,list) or not all(_point(p,reviews) for p in visited):
        raise ValueError('İnceleme ilerleme bilgisi geçersiz.')
    return Session(reviews,cursor,draft,visited,bool(payload.get('finished',False)))

def _legacy(payload,resolver):
    review = _source({'source':payload['kaynak'],'sha256':payload['sha256']},resolver)
    warnings = []
    by_number = {cue.number:i for i,cue in enumerate(review.cues)}
    for row in payload['kararlar']:
        if row.get('karar') == 'Otomatik':
            continue
        i = by_number.get(str(row['blok']))
        if i is None or row['zaman'] != review.cues[i].time:
            raise ValueError('Eski raporun blok/zaman bilgisi kaynakla eşleşmiyor.')
        cue = review.cues[i]
        if row.get('orijinal_cumle') is not None and flat(row['orijinal_cumle']) != flat(cue.text):
            raise ValueError('Eski rapordaki cümle kaynakla eşleşmiyor.')
        phrase = row['ifade']
        positions = list(re.finditer(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',cue.text)) if phrase else []
        start,end = positions[0].span() if len(positions)==1 else (-1,-1)
        choices = row.get('oneriler',[])
        if not isinstance(choices,list):
            choices = []
        if row.get('yeni') and row['yeni'] not in choices:
            choices = choices + [row['yeni']]
        matches = [p for p in review.proposals if p.cue==i and p.category==row['kategori'] and p.phrase==phrase]
        p = matches[0] if matches else Proposal(i,row['kategori'],phrase,choices,start,end)
        if not matches:
            review.proposals.append(p)
        if row['karar'] == 'Kabul':
            try:
                review.decide(p,'Kabul',row.get('yeni',''))
            except ValueError:
                warnings.append(f'Blok {cue.number}: eski kabul güncel kurallara uymadığı için uygulanmadı.')
        elif row['karar'] in ('Reddet','Beklet'):
            review.decide(p,row['karar'],row.get('yeni',''))
        else:
            raise ValueError('Eski raporda geçersiz karar.')
    cursor = next(([0,i] for i,p in enumerate(review.proposals) if p.decision=='Beklet' and review.requires_review(p)),None)
    return Session([review],cursor,legacy=True,warnings=warnings)
