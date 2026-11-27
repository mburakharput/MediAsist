"""Read RAR metadata in Python; stream only validated media members."""
import os
import re
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace
from _vendor import rarfile
from GuvenliDosya import check_cancel
from Yollar import ANA_KLASOR

def canonical_volume(path):
    path=Path(path)
    match=re.fullmatch(r'(?i)(.+\.part)(\d+)(\.rar)',path.name)
    if match and int(match[2])!=1:
        first=path.with_name(match[1]+str(1).zfill(len(match[2]))+match[3])
        if not first.is_file():raise ValueError('Parçalı RAR için ilk parça eksik: '+first.name)
        return first
    if re.fullmatch(r'(?i)\.r\d{2}',path.suffix):
        first=path.with_suffix('.rar')
        if not first.is_file():raise ValueError('Parçalı RAR için ilk .rar dosyası eksik: '+first.name)
        return first
    return path

def archive_stem(path):
    stem=Path(path).stem
    return re.sub(r'(?i)\.part0*1$','',stem) if Path(path).suffix.lower()=='.rar' else stem

def tools(*, resolver=None):
    from BilesenYollari import find_tool,bundled_path,bundled_only,lightweight_build
    bundled=bundled_path('7z')
    if bundled or bundled_only():return dict(unrar=None,sevenzip=str(bundled) if bundled else None,bsdtar=None)
    if lightweight_build():
        resolver=find_tool if resolver is None else resolver
        return dict(unrar=None,sevenzip=resolver('7z'),bsdtar=None)
    def find(names,locations):
        return next((str(p) for p in [*(shutil.which(n) for n in names),*locations] if p and Path(p).is_file()),None)
    return dict(unrar=find(['unrar'],[r'C:\Program Files\WinRAR\UnRAR.exe',r'C:\Program Files (x86)\WinRAR\UnRAR.exe']),
                sevenzip=find(['7z','7zz'],[r'C:\Program Files\7-Zip\7z.exe',r'C:\Program Files (x86)\7-Zip\7z.exe']),
                bsdtar=find(['bsdtar','tar'],[]))

def configure():
    available=tools()
    if available['unrar']:rarfile.UNRAR_TOOL=available['unrar']
    if available['sevenzip']:rarfile.SEVENZIP_TOOL=available['sevenzip']
    if available['bsdtar']:rarfile.BSDTAR_TOOL=available['bsdtar']
    try:rarfile.tool_setup(unrar=bool(available['unrar']),unar=False,sevenzip=bool(available['sevenzip']),sevenzip2=False,bsdtar=bool(available['bsdtar']),force=True)
    except rarfile.Error as exc:raise ValueError('RAR bileşeni eksik. MediaSist paketini yeniden açın. Geliştirme ortamında WinRAR veya 7-Zip de kullanılabilir.') from exc
    return available

def extract_rar(path,staging=None,cancel=None,progress=None):
    from IceriAktarma import safe_member,SUPPORTED,MAX_ENTRIES,MAX_TOTAL
    path=canonical_volume(Path(path).resolve());staging=Path(staging or ANA_KLASOR/'IceriAktarilanlar');staging.mkdir(parents=True,exist_ok=True)
    destination=Path(tempfile.mkdtemp(prefix='rar_',dir=staging));previous_temp=rarfile.HACK_TMP_DIR
    try:
        available=configure();rarfile.HACK_TMP_DIR=str(destination)
        with rarfile.RarFile(path,errors='strict',crc_check=True) as archive:
            if archive.needs_password():raise ValueError('Şifreli RAR desteklenmiyor; önce şifresiyle ayrı bir klasöre açın.')
            if not available['unrar'] and not available['sevenzip'] and (archive.is_solid() or len(archive.volumelist())>1):raise ValueError('Solid veya parçalı RAR için WinRAR ya da 7-Zip gerekiyor.')
            entries=archive.infolist()
            if len(entries)>MAX_ENTRIES:raise ValueError('RAR çok fazla kayıt içeriyor.')
            names=set();chosen=[];total=0
            for info in entries:
                check_cancel(cancel)
                if info.is_symlink() or getattr(info,'file_redir',None):raise ValueError('RAR bağlantı kaydı içeriyor: '+info.filename)
                try:relative=safe_member(SimpleNamespace(filename=info.filename,external_attr=0,flag_bits=1 if info.needs_password() else 0))
                except ValueError as exc:raise ValueError(str(exc).replace('ZIP','RAR')) from exc
                if info.is_dir():continue
                if not info.is_file():raise ValueError('RAR içindeki dosya türü desteklenmiyor: '+info.filename)
                if relative.suffix.lower() not in SUPPORTED:continue
                key=str(relative).casefold()
                if key in names:raise ValueError('RAR içinde aynı hedef adı tekrarlanıyor: '+str(relative))
                names.add(key);total+=info.file_size
                if total>MAX_TOTAL:raise ValueError('RAR açılmış boyut sınırını aşıyor (200 GB).')
                if info.file_size>64*1024**2 and info.file_size>max(1,info.compress_size)*500:raise ValueError('RAR olağandışı sıkıştırma oranı içeriyor.')
                chosen.append((info,relative))
            if total+100*1024**2>shutil.disk_usage(staging).free:raise ValueError('RAR açmak için boş alan yetersiz.')
            files=[]
            for index,(info,relative) in enumerate(chosen,1):
                check_cancel(cancel)
                if progress:progress(f'RAR açılıyor {index}/{len(chosen)}: {relative.name}')
                target=destination.joinpath(*relative.parts)
                if len(str(target))>245:raise ValueError('RAR içindeki dosya yolu Windows için çok uzun: '+relative.name)
                target.parent.mkdir(parents=True,exist_ok=True);written=0
                with archive.open(info) as reader,target.open('xb') as writer:
                    for chunk in iter(lambda:reader.read(4*1024**2),b''):
                        check_cancel(cancel);written+=len(chunk)
                        if written>info.file_size:raise ValueError('RAR boyut bilgisi uyuşmuyor.')
                        writer.write(chunk)
                    writer.flush();os.fsync(writer.fileno())
                if written!=info.file_size:raise ValueError('RAR eksik açıldı.')
                files.append(target)
            return destination,files
    except BaseException as exc:
        shutil.rmtree(destination,ignore_errors=True)
        if isinstance(exc,rarfile.Error):raise ValueError('RAR açılamadı; arşiv veya parçaları eksik/bozuk olabilir: '+str(exc)) from exc
        raise
    finally:rarfile.HACK_TMP_DIR=previous_temp
