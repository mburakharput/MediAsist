"""Organize within one existing series directory; journal its final rename."""
import json
import os
from pathlib import Path
import uuid
from Profiller import execute,validate,file_digest
from GuvenliDosya import atomic_write,check_cancel


def prepare(root,new_root,jobs):
    original=Path(root)
    if original.is_symlink() or (hasattr(original,'is_junction') and original.is_junction()):
        raise ValueError('Bağlantı klasöründe yerinde düzenleme yapılamaz.')
    root=original.resolve();new_root=Path(new_root).resolve()
    if not root.is_dir() or root.parent==root or new_root.parent.resolve()!=root.parent:
        raise ValueError('Yerinde düzenleme aynı üst klasördeki tek dizi klasörü için kullanılabilir.')
    same=str(root).casefold()==str(new_root).casefold()
    if not same and new_root.exists():raise FileExistsError('Dizi klasörü zaten var: '+str(new_root))
    if same:new_root=root
    local=[];rebased=[]
    for source,target in jobs:
        source=Path(source).resolve();target=Path(target).resolve()
        if not source.is_relative_to(root) or not target.is_relative_to(new_root):
            raise ValueError('Bütün dosyalar aynı dizi klasöründe olmalı.')
        inside=root/target.relative_to(new_root)
        local.append((source,inside));rebased.append((new_root/source.relative_to(root),target))
    if not local:raise ValueError("Önce dosya seçin.")
    if len({str(s).casefold() for s,t in local})!=len(local):raise ValueError("Aynı kaynak dosya birden fazla seçildi.")
    errors=validate(local)
    if errors:raise ValueError('\n'.join(errors))
    return root,new_root,local,rebased


def execute_in_place(root,new_root,jobs,journal_dir,cancel=None,progress=None):
    jobs=list(jobs)
    root,new_root,local,rebased=prepare(root,new_root,jobs)
    journal_dir=Path(journal_dir).resolve()
    if journal_dir.is_relative_to(root) or journal_dir.is_relative_to(new_root):raise ValueError('İşlem günlüğü dizi klasörünün dışında olmalı.')
    journal_dir.mkdir(parents=True,exist_ok=True)
    created=set()
    for source,target in local:
        parent=target.parent
        while parent!=root and not parent.exists():
            created.add(str(parent.relative_to(root)));parent=parent.parent
    record=journal_dir/('MediAsist_Yerinde_'+uuid.uuid4().hex+'.json')
    data=dict(schema=1,created_dirs=sorted(created,key=lambda p:len(Path(p).parts),reverse=True),old_root=str(root),new_root=str(new_root),state='planned',file_journal=None,
              root_identity=[root.stat().st_dev,root.stat().st_ino],
              jobs=[{'source':str(s),'target':str(t),'sha256':file_digest(s)} for s,t in jobs])
    def save():atomic_write(record,(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))
    save();renamed=False
    try:
        check_cancel(cancel)
        if root!=new_root:
            if os.name!='nt':raise OSError('Klasör uygulaması yalnız Windows için doğrulandı.')
            root.rename(new_root);renamed=True;data['state']='directory_renamed';save()
        journal=execute(rebased,journal_dir,cancel,progress)
        data.update(state='completed',file_journal=str(journal));save()
    except BaseException as error:
        # execute() rolls back file moves before this restores the directory name.
        failed=[(s,t) for (s,t),item in zip(rebased,data['jobs']) if not s.is_file() or file_digest(s)!=item['sha256']]
        if not failed:
            for relative in data['created_dirs']:
                try:(new_root/relative).rmdir()
                except OSError:pass
        if renamed and not failed:
            try:
                if root.exists():raise FileExistsError(str(root))
                new_root.rename(root);data['state']='rolled_back'
            except Exception as rollback_error:data['state']='rollback_failed';data['rollback_error']=str(rollback_error)
        elif failed:data['state']='rollback_failed'
        else:data['state']='failed'
        data['error']=str(error);save();raise
    moved=[(Path(source),Path(target)) for source,target in jobs if Path(source)!=Path(target)]
    return dict(moved=moved,journal=record,error='',root_rename=(root,new_root))


def undo_in_place(record,journal_dir,cancel=None,progress=None):
    data=json.loads(Path(record).read_text('utf-8'))
    if data.get('schema')!=1 or data.get('state')!='completed':raise ValueError('Tamamlanmış bir yerinde düzenleme günlüğü gerekli.')
    old=Path(data['old_root']);new=Path(data['new_root'])
    if old!=new and old.exists():raise FileExistsError('Özgün klasör adı yeniden kullanılmış; geri alma durduruldu.')
    if new.is_symlink() or (hasattr(new,'is_junction') and new.is_junction()):raise ValueError('Bağlantı klasöründen geri alma yapılamaz.')
    if not new.is_dir() or [new.stat().st_dev,new.stat().st_ino]!=data.get('root_identity'):raise ValueError('Dizi klasörü değişmiş; geri alma durduruldu.')
    for item in data['jobs']:
        target=Path(item['target'])
        if not target.resolve().is_relative_to(new.resolve()) or not Path(item['source']).is_relative_to(old):raise ValueError('İşlem günlüğünde klasör dışı yol var.')
        if not target.is_file() or file_digest(target)!=item.get('sha256'):raise ValueError('Dosya işlemden sonra değişmiş; geri alma durduruldu: '+target.name)
    jobs=[(Path(item['target']),new/Path(item['source']).relative_to(old)) for item in reversed(data['jobs'])]
    result=execute_in_place(new,old,[(s,old/t.relative_to(new)) for s,t in jobs],journal_dir,cancel,progress)
    for relative in data.get('created_dirs',[]):
        directory=old/relative
        if directory.resolve().is_relative_to(old.resolve()):
            try:directory.rmdir()
            except OSError:pass
    data['state']='undone';atomic_write(record,(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))
    return result
