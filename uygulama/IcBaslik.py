"""Edit only a private copy; preserve the original for recovery."""
import os
import shutil
import subprocess
import uuid
from pathlib import Path

def esitle(path, log_enabled=True):
    path=Path(path)
    if path.suffix.lower()!='.mkv':return 'İç başlık yalnız MKV için destekleniyor'
    from BilesenYollari import find_tool
    executable=find_tool('mkvpropedit')
    if not executable:return 'İç başlık güncellenemedi: mkvpropedit bulunamadı'
    from Profiller import file_digest
    from GuvenliDosya import publish
    from MKVIslem import find_mkvmerge,inspect,safe_log
    token=uuid.uuid4().hex[:12];temporary=path.with_name('.'+path.stem+'.'+token+'.temp.mkv');backup=path.with_name('.'+path.name+'.'+token+'.backup')
    moved=False;published=False
    try:
        initial=file_digest(path);original_data=inspect(find_mkvmerge(),path)
        with path.open('rb') as reader,temporary.open('xb') as writer:
            shutil.copyfileobj(reader,writer,4*1024**2);writer.flush();os.fsync(writer.fileno())
        if file_digest(temporary)!=initial:raise OSError('Başlık çalışma kopyası doğrulanamadı.')
        result=subprocess.run([executable,str(temporary),'--edit','info','--set','title='+path.stem],capture_output=True,text=True,encoding='utf8',errors='replace',timeout=60,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:raise RuntimeError('mkvpropedit hata/uyarı verdi; kaynak korundu.')
        updated=inspect(find_mkvmerge(),temporary)
        if updated.get('container',{}).get('properties',{}).get('title')!=path.stem:raise ValueError('Yeni iç başlık doğrulanamadı.')
        from MKVIslem import track_signature
        if track_signature(updated)!=track_signature(original_data):raise ValueError('Parça yapısı değişti; kaynak korundu.')
        with temporary.open('rb+') as handle:os.fsync(handle.fileno())
        if file_digest(path)!=initial:raise ValueError('Kaynak değişti; işlem uygulanmadı.')
        publish(path,backup);moved=True
        publish(temporary,path);published=True
        safe_log(path.parent,'İÇ BAŞLIK TAMAMLANDI',path.name,'Yedek: '+backup.name,enabled=log_enabled)
        return 'İç başlık eşitlendi; orijinal yedek korundu: '+backup.name
    except Exception as exc:
        if moved and not published and not path.exists():
            try:publish(backup,path)
            except Exception:return 'Kurtarma gerekli: '+str(backup)+'; '+str(exc)
        return 'İç başlık güncellenemedi: '+str(exc)
    finally:
        temporary.unlink(missing_ok=True)
