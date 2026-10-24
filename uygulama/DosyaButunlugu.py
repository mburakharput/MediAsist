"""Read-only archive fingerprints and duplicate discovery. No media is modified."""
import hashlib,json,os,stat,tempfile
from pathlib import Path,PurePosixPath

class Cancelled(Exception):pass

def check(cancel):
    if cancel is not None and cancel.is_set():raise Cancelled()

def signature(s):return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)

def digest(path,cancel=None):
    path=Path(path)
    if path.is_symlink() or (hasattr(path,'is_junction') and path.is_junction()):raise ValueError('Bağlantı dosyası atlandı.')
    before=path.stat()
    if not stat.S_ISREG(before.st_mode):raise ValueError('Normal dosya değil.')
    h=hashlib.sha256()
    with path.open('rb') as stream:
        opened=os.fstat(stream.fileno())
        if signature(opened)!=signature(before):raise ValueError('Dosya açılırken değişti.')
        while True:
            check(cancel);chunk=stream.read(4*1024*1024)
            if not chunk:break
            h.update(chunk)
        after=os.fstat(stream.fileno())
    if signature(before)!=signature(after) or opened.st_ctime_ns!=after.st_ctime_ns or signature(before)!=signature(path.stat()):raise ValueError('Dosya okunurken değişti; sonuç kullanılmadı.')
    return h.hexdigest(),before.st_size

def inventory(root,cancel=None,progress=lambda text:None,exclude=()):
    root=Path(root).resolve()
    if not root.is_dir():raise ValueError('Arşiv klasörü bulunamadı.')
    files=[];errors=[];excluded={Path(p).resolve() for p in exclude}
    def walk_error(exc):errors.append(str(exc))
    for base,dirs,names in os.walk(root,followlinks=False,onerror=walk_error):
        check(cancel);parent=Path(base)
        dirs[:]=[n for n in sorted(dirs) if not (parent/n).is_symlink() and not (hasattr(parent/n,'is_junction') and (parent/n).is_junction())]
        for name in sorted(names):
            check(cancel);p=parent/name
            if p in excluded or p.is_symlink():continue
            try:
                s=p.stat()
                if stat.S_ISREG(s.st_mode):files.append((p,s))
            except OSError as exc:errors.append(str(p)+': '+str(exc))
        progress(f'{len(files)} dosya bulundu…')
    return root,files,errors

def scan(root,mode='duplicates',cancel=None,progress=lambda text:None,baseline=None,exclude=()):
    if mode not in ('duplicates','snapshot','compare'):raise ValueError('Geçersiz kontrol türü.')
    result=dict(rows=[],errors=[],cancelled=False,complete=False,records=[],files=0,hashed=0)
    try:
        root,files,errors=inventory(root,cancel,progress,exclude);result['errors']=errors;result['files']=len(files)
        sizes={}
        for p,s in files:sizes.setdefault(s.st_size,[]).append((p,s))
        candidates=[v for group in sizes.values() if len(group)>1 for v in group] if mode=='duplicates' else files
        hashes={};physical=set()
        for p,s in candidates:
            check(cancel);relative=p.relative_to(root).as_posix();progress(f"{result['hashed']+1}/{len(candidates)} okunuyor: {relative}")
            try:
                value,size=digest(p,cancel);result['hashed']+=1
                result['records'].append(dict(path=relative,size=size,sha256=value))
                if mode=='duplicates':
                    identity=(s.st_dev,s.st_ino) if s.st_ino else str(p)
                    if identity in physical:continue
                    physical.add(identity);hashes.setdefault((size,value),[]).append(relative)
            except (OSError,ValueError) as exc:result['errors'].append(relative+': '+str(exc))
        if mode=='duplicates':
            group=0
            for (size,value),paths in hashes.items():
                if len(paths)<2:continue
                group+=1
                for path in paths:result['rows'].append(dict(path=path,status=f'Aynı içerik · grup {group}',size=size,sha256=value))
            result['groups']=group
        elif mode=='compare':
            old={r['path']:r for r in baseline['files']};new={r['path']:r for r in result['records']};seen={p.relative_to(root).as_posix() for p,s in files}
            for name in sorted(set(old)|set(new)):
                a=old.get(name);b=new.get(name)
                status='Okunamadı' if name in seen and b is None else 'Doğrulanamadı' if b is None and result['errors'] else 'Eksik' if b is None else 'Yeni dosya' if a is None else 'Aynı' if (a['size'],a['sha256'])==(b['size'],b['sha256']) else 'Değişmiş'
                result['rows'].append(dict(b or a,status=status))
        else:result['rows']=[dict(r,status='Parmak izi hesaplandı') for r in result['records']]
        result['complete']=not result['errors']
    except Cancelled:result['cancelled']=True
    return result

def read_manifest(path):
    path=Path(path)
    if path.stat().st_size>64*1024*1024:raise ValueError('Kontrol kaydı çok büyük.')
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data,dict) or data.get('format')!='MediAsist-SHA256-1' or not isinstance(data.get('files'),list):raise ValueError('Geçersiz MediaSist kontrol kaydı.')
    seen=set()
    for r in data['files']:
        if not isinstance(r,dict):raise ValueError('Geçersiz kayıt satırı.')
        name=r.get('path');size=r.get('size');value=r.get('sha256')
        if not isinstance(name,str) or not name or '\\' in name or ':' in name or PurePosixPath(name).is_absolute() or '..' in PurePosixPath(name).parts or name in seen:raise ValueError('Geçersiz veya yinelenen dosya yolu.')
        if type(size) is not int or size<0 or not isinstance(value,str) or len(value)!=64 or any(c not in '0123456789abcdef' for c in value):raise ValueError('Geçersiz dosya parmak izi.')
        seen.add(name)
    return data

def write_manifest(path,result):
    if not result['complete'] or result['cancelled']:raise ValueError('Eksik veya durdurulmuş kontrol kaydedilemez.')
    # Exclusive creation keeps prior reference records intact.
    payload=json.dumps(dict(format='MediAsist-SHA256-1',files=result['records']),ensure_ascii=False,indent=2)
    target=Path(path);temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=target.parent,prefix='.MediaSist-kayit-',suffix='.tmp',delete=False) as stream:
            temporary=Path(stream.name);stream.write(payload);stream.flush();os.fsync(stream.fileno())
        if os.name=='nt':os.rename(temporary,target)
        else:os.link(temporary,target)
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)
