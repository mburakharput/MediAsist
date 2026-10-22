"""TMDB search and reversible, folder-local Windows icons."""
import configparser,ctypes,json,os,re,struct,uuid
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlencode
API='https://api.themoviedb.org/3/'
IMAGE='https://image.tmdb.org/t/p/w500'
MARKER='.mediasist-poster.json'
ICON='.mediasist-poster.ico'

def request_json(route,token,params):
    if not token.strip():raise ValueError('TMDB API anahtarı veya okuma erişim belirteci gerekli.')
    headers={'Accept':'application/json','User-Agent':'MediAsist/1.0'}
    if len(token.strip())==32 and re.fullmatch('[0-9a-fA-F]+',token.strip()):params=dict(params,api_key=token.strip())
    else:headers['Authorization']='Bearer '+token.strip()
    try:
        with urlopen(Request(API+route+'?'+urlencode(params),headers=headers),timeout=20) as response:return json.load(response)
    except Exception:raise ValueError('TMDB bağlantısı kurulamadı. Anahtarı ve internet bağlantısını kontrol edin.') from None

def search(query,kind,token,year=''):
    route='search/tv' if kind=='Dizi' else 'search/movie'
    params=dict(query=query,language='tr-TR',include_adult='false')
    if year and re.fullmatch(r'\d{4}',str(year)):params['first_air_date_year' if kind=='Dizi' else 'year']=year
    return request_json(route,token,params).get('results',[])[:20]

def download_poster(path):
    if not isinstance(path,str) or not re.fullmatch(r'/[A-Za-z0-9_.-]+',path):raise ValueError('Poster adresi geçersiz.')
    try:
        with urlopen(Request(IMAGE+path,headers={'User-Agent':'MediAsist/1.0'}),timeout=25) as response:
            data=response.read(12*1024*1024+1)
        if len(data)>12*1024*1024:raise ValueError()
        return data
    except Exception:raise ValueError('Poster indirilemedi. İnternet bağlantısını kontrol edin.') from None

def icon_bytes(data):
    from PySide6 import QtCore as C,QtGui as G
    image=G.QImage.fromData(data)
    if image.isNull() or image.width()>10000 or image.height()>10000:raise ValueError('Poster görüntüsü okunamadı.')
    canvas=G.QImage(256,256,G.QImage.Format.Format_ARGB32);canvas.fill(C.Qt.GlobalColor.transparent)
    scaled=image.scaled(256,256,C.Qt.AspectRatioMode.KeepAspectRatio,C.Qt.TransformationMode.SmoothTransformation)
    painter=G.QPainter(canvas);painter.drawImage((256-scaled.width())//2,(256-scaled.height())//2,scaled);painter.end()
    buffer=C.QBuffer();buffer.open(C.QIODevice.OpenModeFlag.WriteOnly)
    if not canvas.save(buffer,'PNG'):raise ValueError('Simge oluşturulamadı.')
    png=bytes(buffer.data())
    return struct.pack('<HHH',0,1,1)+struct.pack('<BBBBHHII',0,0,0,0,1,32,len(png),22)+png

def attributes(path,value=None):
    if os.name!='nt':raise OSError('Klasör simgesi Windows gerektirir.')
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GetFileAttributesW.argtypes=[ctypes.c_wchar_p];kernel.GetFileAttributesW.restype=ctypes.c_uint32
    kernel.SetFileAttributesW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32];kernel.SetFileAttributesW.restype=ctypes.c_int
    if value is None:
        result=kernel.GetFileAttributesW(str(path))
        if result==0xffffffff:raise ctypes.WinError(ctypes.get_last_error())
        return result
    if not kernel.SetFileAttributesW(str(path),value):raise ctypes.WinError(ctypes.get_last_error())

def notify(folder):
    if os.name=='nt':
        try:ctypes.windll.shell32.SHChangeNotify(0x08000000,0,None,None)
        except Exception:pass

def ini_content(raw):
    if raw is None:return '[.ShellClassInfo]\r\nIconResource='+ICON+',0\r\n'
    try:
        text=raw.decode('utf-16') if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else raw.decode('utf-8-sig')
    except UnicodeError:
        try:text=raw.decode('mbcs')
        except Exception:raise ValueError('Mevcut desktop.ini kodlaması okunamadı; değiştirilmedi.')
    lines=text.splitlines();result=[];inside=False;found=False
    for line in lines:
        if re.match(r'^\s*\[.*\]\s*$',line):
            if inside:result.append('IconResource='+ICON+',0')
            inside=line.strip().casefold()=='[.shellclassinfo]';found|=inside
        if inside and re.match(r'^\s*(IconResource|IconFile|IconIndex)\s*=',line,re.I):continue
        result.append(line)
    if inside:result.append('IconResource='+ICON+',0')
    if not found:result+=['[.ShellClassInfo]','IconResource='+ICON+',0']
    return '\r\n'.join(result)+'\r\n'

def install(folder,data,identity):
    folder=Path(folder).absolute()
    if not folder.is_dir():raise ValueError('Önce mevcut bir klasör seçin. Taşıma yapacaksanız işlemden sonra simge uygulayın.')
    if folder.is_symlink() or (hasattr(folder,'is_junction') and folder.is_junction()):raise ValueError('Bağlantı klasörüne simge uygulanmaz.')
    ini=folder/'desktop.ini';icon=folder/ICON;marker=folder/MARKER
    if marker.exists() or icon.exists():raise ValueError('Bu klasörde MediAsist simgesi var. Önce Simgeyi geri al seçeneğini kullanın.')
    if ini.is_symlink() or icon.is_symlink():raise ValueError('Simge dosya yolu bir bağlantı olamaz.')
    ico=icon_bytes(data);raw=ini.read_bytes() if ini.exists() else None;oldattrs=attributes(folder);iniattrs=attributes(ini) if ini.exists() else None
    newini=ini_content(raw).encode('utf-16');backup=('.mediasist-desktop-'+uuid.uuid4().hex+'.bak') if raw is not None else None
    state=dict(version=1,folder_attrs=oldattrs,ini_attrs=iniattrs,backup=backup,identity=identity,icon=ICON)
    import hashlib
    state['ini_hash']=hashlib.sha256(newini).hexdigest();state['icon_hash']=hashlib.sha256(ico).hexdigest()
    state['backup_hash']=hashlib.sha256(raw).hexdigest() if raw is not None else None
    wrote_ini=False;made_marker=False;made_icon=False;made_backup=False
    try:
        if backup:
            with (folder/backup).open('xb') as f:f.write(raw)
            made_backup=True
        with icon.open('xb') as f:f.write(ico)
        made_icon=True
        with marker.open('x',encoding='utf8') as f:json.dump(state,f,ensure_ascii=False,indent=2)
        made_marker=True
        if ini.exists():attributes(ini,iniattrs & ~(1|2|4))
        wrote_ini=True
        with ini.open('wb') as f:f.write(newini)
        attributes(ini,(iniattrs or 0)|2|4);attributes(icon,attributes(icon)|2)
        attributes(marker,attributes(marker)|2)
        if backup:attributes(folder/backup,attributes(folder/backup)|2)
        attributes(folder,oldattrs|1)
        notify(folder)
    except Exception:
        if wrote_ini:
            attributes(ini,attributes(ini)&~(1|2|4))
            if raw is not None:ini.write_bytes(raw);attributes(ini,iniattrs)
            else:ini.unlink()
        attributes(folder,oldattrs)
        for path,made in [(marker,made_marker),(icon,made_icon),(folder/backup if backup else None,made_backup)]:
            if made and path.exists():path.unlink()
        raise

def restore(folder):
    import hashlib
    folder=Path(folder).resolve();marker=folder/MARKER;state=json.loads(marker.read_text(encoding='utf8'));ini=folder/'desktop.ini';icon=folder/ICON
    if state.get('version')!=1 or state.get('icon')!=ICON:raise ValueError('Simge kaydı geçersiz.')
    backup=state.get('backup')
    if backup is not None and not re.fullmatch(r'\.mediasist-desktop-[0-9a-f]{32}\.bak',backup):raise ValueError('Yedek yolu geçersiz.')
    if any(p.is_symlink() for p in [ini,icon,marker]):raise ValueError('Simge dosyası bağlantı; işlem durduruldu.')
    if not ini.is_file() or hashlib.sha256(ini.read_bytes()).hexdigest()!=state['ini_hash']:raise ValueError('desktop.ini sonradan değişmiş; güvenlik için geri alınmadı.')
    if not icon.is_file() or hashlib.sha256(icon.read_bytes()).hexdigest()!=state['icon_hash']:raise ValueError('Simge sonradan değişmiş; güvenlik için geri alınmadı.')
    if backup and (folder/backup).is_symlink():raise ValueError('Yedek bir bağlantı olamaz.')
    raw=(folder/backup).read_bytes() if backup else None
    if backup and (not state.get('backup_hash') or hashlib.sha256(raw).hexdigest()!=state['backup_hash']):raise ValueError('Yedek doğrulanamadı; mevcut desktop.ini korundu.')
    attributes(ini,attributes(ini)&~(1|2|4))
    if raw is None:ini.unlink()
    else:ini.write_bytes(raw);attributes(ini,state['ini_attrs'])
    attributes(folder,state['folder_attrs']);icon.unlink();marker.unlink()
    if backup:(folder/backup).unlink()
    notify(folder)

def save_token(path,token):
    import win32crypt
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    encrypted=win32crypt.CryptProtectData(token.encode('utf8'),'MediAsist TMDB',None,None,None,0)
    from GuvenliDosya import atomic_write
    atomic_write(path,encrypted)

def load_token(path):
    try:
        import win32crypt
        return win32crypt.CryptUnprotectData(Path(path).read_bytes(),None,None,None,0)[1].decode('utf8')
    except Exception:return ''
