"""GitHub release checks, verified downloads and guarded installed-app updates."""
import base64,hashlib,json,os,re,subprocess,tempfile,urllib.request,urllib.error
from pathlib import Path
from urllib.parse import urlsplit
import update_signature

class UpdateError(RuntimeError): pass
class PatchIncompatible(UpdateError): pass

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

def safe_installer_name(name):
    return (isinstance(name,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,119}\.exe',name,re.I)
            and '..' not in name and '/' not in name and '\\' not in name)

def candidate(config,release):
    if release.get('draft') or release.get('prerelease'): return None
    full_tag=release.get('tag_name','')
    if not full_tag.startswith(config['tag_prefix']): return None
    tag=full_tag[len(config['tag_prefix']):]
    if version(tag)<=version(config['version']): return None
    patch_item=patch_candidate(config,release,tag)
    if patch_item:return patch_item
    prefix=f"https://github.com/{config['repository']}/releases/download/{full_tag}/"
    links={}
    for kind,suffix in (('manifest','-manifest.json'),('signature','-manifest.json.sig')):
        wanted=f"{config['asset_prefix']}-{tag.removeprefix('v')}{suffix}"
        found=[a for a in release.get('assets',[]) if a.get('name')==wanted and a.get('state')=='uploaded']
        link=found[0].get('browser_download_url','') if len(found)==1 else ''
        if not link.startswith(prefix) or link[len(prefix):]!=wanted:
            raise UpdateError('The signed release record is missing or ambiguous.')
        allowed_url(link);links[kind+'_url']=link
    return dict(version=tag.removeprefix('v'),tag=full_tag,release=release,**links)

def _read_small(url,limit=16*1024):
    with open_url(url) as response: data=response.read(limit+1)
    if len(data)>limit: raise UpdateError('İmzalı sürüm kaydı geçersiz.')
    try: return data.decode('ascii')
    except UnicodeDecodeError: raise UpdateError('İmzalı sürüm kaydı geçersiz.') from None

def _manifest_json(raw):
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result: raise ValueError('Duplicate signed field')
            result[key]=value
        return result
    return json.loads(raw,object_pairs_hook=unique)

def _signed_manifest(config,item):
    try:
        key=bytes.fromhex(config['signing_public_key'])
        signature=bytes.fromhex(item['signature'].strip())
        manifest=item['manifest'].encode('ascii')
        signed=_manifest_json(manifest)
    except (KeyError,ValueError,AttributeError,TypeError,UnicodeError):
        raise UpdateError('Signed release record could not be read.') from None
    if not update_signature.verify(key,manifest,signature):
        raise UpdateError('Release record signature could not be verified.')
    return manifest,signed

def authenticate(config,item):
    # Only the trusted signature can authorize installer identity and content.
    _manifest,signed=_signed_manifest(config,item)
    expected=dict(schema=1,app=config['asset_prefix'],version=item['version'],
                  tag=config['tag_prefix']+item['version'],name=item['name'],
                  size=item['size'],sha256=item['sha256'])
    if (signed!=expected or type(signed.get('schema')) is not int
            or type(signed.get('size')) is not int or not safe_installer_name(signed.get('name'))):
        raise UpdateError('Signed installer record does not match the selected release.')

def signed_item(config,item):
    item=dict(item,manifest=_read_small(item['manifest_url']),signature=_read_small(item['signature_url']))
    if item.get('kind') == 'patch':
        authenticate_patch(config,item)
        return item
    _manifest,signed=_signed_manifest(config,item)
    if (signed.get('schema')!=1 or signed.get('app')!=config['asset_prefix']
            or signed.get('version')!=item['version']
            or signed.get('tag')!=config['tag_prefix']+item['version']
            or type(signed.get('schema')) is not int or type(signed.get('size')) is not int
            or not safe_installer_name(signed.get('name'))):
        raise UpdateError('Signed installer identity or filename is invalid.')
    release=item.get('release')
    if not isinstance(release,dict):
        raise UpdateError('Release metadata is missing.')
    matches=[a for a in release.get('assets',[]) if a.get('name')==signed['name'] and a.get('state')=='uploaded']
    if len(matches)!=1:
        raise UpdateError('The signed installer asset is missing or ambiguous.')
    asset=matches[0];digest=asset.get('digest','');size=asset.get('size')
    if (not re.fullmatch(r'sha256:[0-9a-f]{64}',digest)
            or digest[7:]!=signed.get('sha256') or size!=signed.get('size')
            or not isinstance(size,int) or not 0<size<=2*1024**3):
        raise UpdateError('Published installer metadata does not match its signed record.')
    prefix=f"https://github.com/{config['repository']}/releases/download/{item['tag']}/"
    url=asset.get('browser_download_url','')
    allowed_url(url)
    if not url.startswith(prefix) or url[len(prefix):]!=signed['name']:
        raise UpdateError('Signed installer URL does not match the release.')
    item.update(name=signed['name'],url=url,size=size,sha256=signed['sha256'])
    authenticate(config,item)
    return item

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
        best=max(candidates,key=lambda x:version(x['version'])) if candidates else None
        try:
            return signed_item(config,best) if best else None
        except PatchIncompatible:
            return check(dict(config, patches_disabled=True))
    except urllib.error.HTTPError as exc:
        if exc.code==404: raise UpdateError('Güncelleme deposuna erişilemiyor.') from None
        raise UpdateError('Güncelleme servisine erişilemiyor.') from None

def download(config,item,progress=None):
    authenticate(config,item)
    # Unique per-download directory; never overwrite application or user files.
    directory=Path(tempfile.mkdtemp(prefix='verified-app-update-'))
    part=directory/'installer.partial';target=directory/item['name']
    digest=hashlib.sha256();size=0
    try:
        if progress: progress(0,item['size'])
        with open_url(item['url']) as response,part.open('xb') as output:
            while block:=response.read(1024*1024):
                size+=len(block)
                if size>item['size']: raise UpdateError('İndirme boyutu beklenenden büyük.')
                digest.update(block);output.write(block)
                if progress: progress(size,item['size'])
        if size!=item['size'] or digest.hexdigest()!=item['sha256']: raise UpdateError('Kurulum dosyası bütünlük kontrolünden geçmedi.')
        part.rename(target);return target
    except BaseException:
        part.unlink(missing_ok=True)
        directory.rmdir()
        raise

"""Verified in-place update handoff; no forced close and no silent data loss."""
def installation_command(path,config,item,*,repair=False):
    import sys
    path=Path(path).resolve()
    if os.name!='nt' or not getattr(sys,'frozen',False):
        raise UpdateError('Bu işlem kurulu Windows uygulamasında kullanılabilir. İlk kurulum için Setup dosyasını kullanın.')
    executable=Path(sys.executable).resolve();directory=executable.parent
    if executable.name.casefold()!=(config['asset_prefix']+'.exe').casefold() or not any(directory.glob('unins*.exe')):
        raise UpdateError('Önce uygulamayı Setup ile kurun. Taşınabilir kopya otomatik olarak değiştirilmez.')
    if path.name!=item['name'] or version(item['version'])<version(config['version']) or (not repair and version(item['version'])==version(config['version'])):
        raise UpdateError('Güncelleme sürümü veya kurulum adı eşleşmiyor.')
    if path.stat().st_size!=item['size'] or hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:
        raise UpdateError('Kurulum dosyası değişmiş; güncelleme durduruldu.')
    authenticate(config,item)
    def literal(value):return "'"+str(value).replace("'","''")+"'"
    log=path.parent/'update-install.log'
    arguments=subprocess.list2cmdline(['/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/NOCLOSEAPPLICATIONS','/DIR='+str(directory),'/LOG='+str(log)])
    script=f"""$ErrorActionPreference='Stop'
try {{
  $old=Get-Process -Id {os.getpid()} -ErrorAction SilentlyContinue
  if ($old) {{ Wait-Process -InputObject $old -Timeout 300 -ErrorAction Stop }}
  $stream=[IO.File]::Open({literal(path)},[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
  $sha=[Security.Cryptography.SHA256]::Create()
  try {{
    $actual=([BitConverter]::ToString($sha.ComputeHash($stream))).Replace('-','').ToLowerInvariant()
    if ($stream.Length -ne {item['size']} -or $actual -ne {literal(item['sha256'])}) {{ throw 'Kurulum dosyası değişmiş.' }}
    $setup=Start-Process -FilePath {literal(path)} -ArgumentList {literal(arguments)} -Verb RunAs -PassThru -Wait
  }} finally {{ $sha.Dispose(); $stream.Dispose() }}
  if ($setup.ExitCode -eq 0) {{ Start-Process -FilePath {literal(executable)} -WorkingDirectory {literal(directory)} }}
  elseif ($setup.ExitCode -eq 3010) {{
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show('Güncellemeyi tamamlamak için Windows yeniden başlatılmalı.','Güncelleme') | Out-Null
  }} else {{ throw ('Kurulum tamamlanamadı. Kod: '+$setup.ExitCode) }}
}} catch {{
  Add-Type -AssemblyName PresentationFramework
  [System.Windows.MessageBox]::Show(('Güncelleme tamamlanamadı. '+$_.Exception.Message+' Kurulum kaydı: '+{literal(log)}),'Güncelleme') | Out-Null
}}
"""
    executable_ps=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    return [str(executable_ps),'-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(script.encode('utf-16-le')).decode('ascii')]

def launch_prepared(command):
    if isinstance(command,PreparedPatch): return command.launch()
    return subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True,creationflags=0x08000200)

def download_for_install(config,item,progress=None):
    if item.get("kind") == "patch":
        return prepare_patch(config,item,progress)
    path=download(config,item,progress)
    return installation_command(path,config,item)



def download_for_repair(config,progress=None):
    # Only a signed current/newer installer can repair this exact installed app.
    item=check(dict(config,version='0.0.0',patches_disabled=True))
    if not item or version(item['version'])<version(config['version']):
        raise UpdateError('Bu sürüm için doğrulanmış onarım paketi bulunamadı.')
    path=download(config,item)
    return installation_command(path,config,item,repair=True)


def patch_candidate(config, release, tag):
    import sys
    if config.get('patches_disabled') or not getattr(sys, 'frozen', False): return None
    stem=f"{config['asset_prefix']}-{tag.removeprefix('v')}-patch"
    assets=release.get('assets', [])
    if not any(a.get('name') == stem+'.zip' for a in assets): return None
    prefix=f"https://github.com/{config['repository']}/releases/download/{release['tag_name']}/"
    links={}
    for key,suffix in [('url','.zip'),('manifest_url','-manifest.json'),('signature_url','-manifest.json.sig')]:
        found=[a for a in assets if a.get('name')==stem+suffix and a.get('state')=='uploaded']
        if len(found)!=1 or found[0].get('browser_download_url')!=prefix+stem+suffix:
            raise UpdateError('Yama kaynağı eşleşmiyor.')
        links[key]=allowed_url(found[0]['browser_download_url'])
    return dict(kind='patch',version=tag.removeprefix('v'),**links)


def authenticate_patch(config,item):
    try:
        manifest=item['manifest'].encode('ascii')
        info=_manifest_json(manifest)
        valid=update_signature.verify(bytes.fromhex(config['signing_public_key']),manifest,bytes.fromhex(item['signature'].strip()))
        if not valid or info['version']!=item['version'] or info['app']!=config['asset_prefix']:
            raise ValueError()
    except (ValueError,KeyError,TypeError,AttributeError):
        raise UpdateError('Yama kaydı doğrulanamadı.') from None
    if info.get('base_version')!=config.get('base_version',config['version']):
        raise PatchIncompatible('Bu yama için tam kurulum gerekli.')


class PreparedPatch:
    def __init__(self,config,item,archive):
        self.config=dict(config); self.item=dict(item); self.archive=archive

    def launch(self):
        import sys
        from patch_runtime import Store,root_for
        # Called only after the window has accepted closing. Reverify everything.
        Store(root_for(self.config),self.config).activate(self.item['manifest'].encode('ascii'),self.item['signature'],self.archive)
        return subprocess.Popen([sys.executable],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True,creationflags=0x08000200)


def prepare_patch(config,item,progress=None):
    import sys
    from patch_runtime import Store,root_for
    from signed_patch import MAX_ARCHIVE
    if not getattr(sys,'frozen',False): raise UpdateError('Yama için yeni tam kurulum gerekli.')
    authenticate_patch(config,item)
    with open_url(item['url']) as response:
        archive=response.read(MAX_ARCHIVE+1)
    info,_=Store(root_for(config),config).validate(item['manifest'].encode('ascii'),item['signature'],archive)
    if info['version']!=item['version']: raise UpdateError('Yama sürümü eşleşmiyor.')
    if progress: progress(len(archive),len(archive))
    return PreparedPatch(config,item,archive)
