
"""Read-only program resources and per-user installed-app data."""
from pathlib import Path
import os,sys,shutil,tempfile

UYGULAMA_KLASORU=Path(__file__).resolve().parent
PROGRAM_KLASORU=Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else UYGULAMA_KLASORU.parent
KAYNAK_KLASORU=Path(sys._MEIPASS) if getattr(sys,'frozen',False) else PROGRAM_KLASORU

def _copy_legacy_settings(source,target):
    """Copy only known user-data folders, without removing or replacing originals."""
    for name in ('Ayarlar','Raporlar','Oturumlar'):
        old=source/name
        if not old.is_dir() or old.is_symlink():continue
        for item in old.rglob('*'):
            if item.is_symlink() or not item.is_file():continue
            relative=item.relative_to(source)
            if any(parent.is_symlink() for parent in item.parents if parent.is_relative_to(source)):continue
            destination=target/relative
            destination.parent.mkdir(parents=True,exist_ok=True)
            if destination.exists():continue
            temporary=None
            try:
                with item.open('rb') as src,tempfile.NamedTemporaryFile(dir=destination.parent,prefix='.migration-',delete=False) as dst:
                    temporary=Path(dst.name);shutil.copyfileobj(src,dst);dst.flush();os.fsync(dst.fileno())
                try:
                    if os.name=='nt':temporary.rename(destination)
                    else:os.link(temporary,destination)
                except FileExistsError:pass
            finally:
                if temporary:temporary.unlink(missing_ok=True)

def data_directory():
    override=os.environ.get('MEDIASIST_DATA_DIR')
    if override:return Path(override).expanduser().resolve()
    if not getattr(sys,'frozen',False):return PROGRAM_KLASORU
    if not any(PROGRAM_KLASORU.glob('unins*.exe')):return PROGRAM_KLASORU
    local=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'AppData'/'Local')))
    target=local/'MediAsist'
    target.mkdir(parents=True,exist_ok=True)
    for old in (local/'Programs'/'MediAsist',PROGRAM_KLASORU):
        if old.resolve()!=target.resolve():_copy_legacy_settings(old,target)
    return target

ANA_KLASOR=data_directory()
RAPOR_KLASORU=ANA_KLASOR/'Raporlar'
OTURUM_KLASORU=ANA_KLASOR/'Oturumlar'
if getattr(sys,'frozen',False):
    for folder in (ANA_KLASOR/'Ayarlar',RAPOR_KLASORU,OTURUM_KLASORU):folder.mkdir(parents=True,exist_ok=True)
