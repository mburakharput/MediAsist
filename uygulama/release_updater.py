"""GitHub release checks and verified downloads. No embedded credentials or silent install."""
import base64,hashlib,json,os,re,subprocess,tempfile,urllib.request,urllib.error
from pathlib import Path
from urllib.parse import urlsplit

class UpdateError(RuntimeError): pass

def version(value):
    if not isinstance(value,str) or not re.fullmatch(r'v?\d+(?:\.\d+){1,3}',value):
        raise UpdateError('Geçersiz sürüm.')
    parts=tuple(map(int,value.removeprefix('v').split('.')))
    return parts+(0,)*(4-len(parts))

def allowed_url(url):
    p=urlsplit(url)
    if p.scheme!='https' or p.username or p.password or p.port not in (None,443) or p.hostname not in {'api.github.com','github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'}:
        raise UpdateError('Güncelleme adresi doğrulanamadı.')
    return url

class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        allowed_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def open_url(url):
    req=urllib.request.Request(allowed_url(url),headers={'User-Agent':'Windows-App-Updater','Accept':'application/vnd.github+json'})
    return urllib.request.build_opener(Redirects()).open(req,timeout=30)

def candidate(config,release):
    if release.get('draft') or release.get('prerelease'): return None
    full_tag=release.get('tag_name','')
    if not full_tag.startswith(config['tag_prefix']): return None
    tag=full_tag[len(config['tag_prefix']):]
    if version(tag)<=version(config['version']): return None
    name=f"{config['asset_prefix']}-{tag.removeprefix('v')}-Setup-x64.exe"
    matches=[a for a in release.get('assets',[]) if a.get('name')==name and a.get('state')=='uploaded']
    if len(matches)!=1: raise UpdateError('Bu sürümün kurulum dosyası bulunamadı.')
    asset=matches[0];digest=asset.get('digest','')
    if not re.fullmatch('sha256:[0-9a-f]{64}',digest): raise UpdateError('Kurulumun SHA-256 özeti yok.')
    size=asset.get('size',0)
    if not isinstance(size,int) or not 0<size<=2*1024**3: raise UpdateError('Kurulum boyutu geçersiz.')
    url=asset.get('browser_download_url','');allowed_url(url)
    prefix=f"https://github.com/{config['repository']}/releases/download/{full_tag}/"
    if not url.startswith(prefix) or url[len(prefix):]!=name: raise UpdateError('Kurulum kaynağı eşleşmiyor.')
    return dict(version=tag.removeprefix('v'),name=name,url=url,size=size,sha256=digest[7:])

def check(config):
    repo=config.get('repository','')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo):
        raise UpdateError('Güncelleme deposu henüz etkinleştirilmedi.')
    candidates=[]
    try:
        for page in range(1,11):
            with open_url(f'https://api.github.com/repos/{repo}/releases?per_page=100&page={page}') as response:
                body=response.read(4*1024**2+1)
            if len(body)>4*1024**2: raise UpdateError('Sürüm yanıtı çok büyük.')
            releases=json.loads(body)
            if not isinstance(releases,list): raise UpdateError('Geçersiz sürüm yanıtı.')
            for release in releases:
                item=candidate(config,release)
                if item: candidates.append(item)
            if len(releases)<100: break
        else: raise UpdateError('Sürüm listesi sınırı aşıldı; elle denetleyin.')
        return max(candidates,key=lambda x:version(x['version'])) if candidates else None
    except urllib.error.HTTPError as exc:
        if exc.code==404: raise UpdateError('Güncelleme deposuna erişilemiyor.') from None
        raise UpdateError('Güncelleme servisine erişilemiyor.') from None

def verify_publisher(path,thumbprints):
    if os.name!='nt' or not thumbprints: raise UpdateError('Güvenilir Windows yayıncı sertifikası henüz tanımlanmadı.')
    quoted=str(path).replace("'","''")
    script="$s=Get-AuthenticodeSignature -LiteralPath '"+quoted+"'; [pscustomobject]@{Status=[string]$s.Status;Thumbprint=$s.SignerCertificate.Thumbprint}|ConvertTo-Json -Compress"
    encoded=base64.b64encode(script.encode('utf-16-le')).decode('ascii')
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-EncodedCommand',encoded],capture_output=True,text=True,check=True,creationflags=0x08000000)
    data=json.loads(result.stdout)
    if data.get('Status')!='Valid' or data.get('Thumbprint','').upper() not in {x.upper() for x in thumbprints}:
        raise UpdateError('Kurulumun yayıncı imzası doğrulanamadı.')

def download(config,item):
    # Unique per-download directory; never overwrite application or user files.
    directory=Path(tempfile.mkdtemp(prefix='verified-app-update-'))
    part=directory/'installer.partial';target=directory/item['name']
    digest=hashlib.sha256();size=0
    try:
        with open_url(item['url']) as response,part.open('xb') as output:
            while block:=response.read(1024*1024):
                size+=len(block)
                if size>item['size']: raise UpdateError('İndirme boyutu beklenenden büyük.')
                digest.update(block);output.write(block)
        if size!=item['size'] or digest.hexdigest()!=item['sha256']: raise UpdateError('Kurulum dosyası bütünlük kontrolünden geçmedi.')
        verify_publisher(part,config.get('publisher_thumbprints',[]))
        part.rename(target);return target
    except BaseException:
        part.unlink(missing_ok=True)
        directory.rmdir()
        raise

def launch(path):
    # Interactive installer: no silent close, forced termination, or unsaved-work loss.
    subprocess.Popen([str(path),'/NOCLOSEAPPLICATIONS'],close_fds=True)
