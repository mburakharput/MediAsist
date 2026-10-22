"""Validate journal evidence before proposing reverse file operations."""
import json
import re
from pathlib import Path
from Profiller import file_digest,validate
from GuvenliDosya import check_cancel

def undo_plan(journal,cancel=None,progress=None):
    journal=Path(journal)
    if journal.stat().st_size>20*1024**2:raise ValueError('İşlem günlüğü çok büyük.')
    entries={}
    for line in journal.read_text(encoding='utf8').splitlines():
        if not line.strip():continue
        record=json.loads(line)
        if not isinstance(record,dict) or not all(isinstance(record.get(k),str) for k in ('state','source','target')):raise ValueError('Günlük kaydı bozuk.')
        entries[(record['source'],record['target'])]=record
    jobs=[]
    for (source,target),record in reversed(list(entries.items())):
        check_cancel(cancel)
        if record['state']=='rolled_back':continue
        old,new=Path(source),Path(target)
        if old.exists() and not new.exists():continue
        digest=record.get('sha256','')
        if not re.fullmatch('[a-f0-9]{64}',digest):raise ValueError('Bu eski günlükte dosya özeti yok; otomatik geri alma güvenli değil.')
        if old.exists() or not new.is_file():raise ValueError('Dosyaların son konumu belirsiz; üzerine yazmadan işlem durduruldu: '+str(new))
        if progress:progress('Geçmiş işlem doğrulanıyor: '+new.name)
        if file_digest(new)!=digest:raise ValueError('İşlemden sonra dosya değişmiş; geri alınmadı: '+str(new))
        jobs.append((new,old))
    errors=validate(jobs)
    if errors:raise ValueError('\n'.join(errors))
    return jobs
