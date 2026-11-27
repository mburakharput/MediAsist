from pathlib import Path
import json,os,hashlib,urllib.request,zipfile,subprocess,shutil
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]

def run(*args): subprocess.run(args,cwd=ROOT,check=True)

def dependency():
    info=ROOT/'build-dependency.json'
    if not info.exists():return
    config=json.loads(info.read_text());dest=ROOT/config['destination']
    if not dest.resolve().is_relative_to(ROOT.resolve()):
        raise SystemExit('Unsafe tool destination')
    # A CI preparation step may reconstruct the same pinned files directly
    # from vendor archives. Trust the full file manifest, never mere presence.
    for relative in config['files']:
        if '\\' in relative or not (dest/relative).resolve().is_relative_to(dest.resolve()):
            raise SystemExit('Unsafe tool path')
    if config['files'] and all((dest/name).is_file() and hashlib.sha256((dest/name).read_bytes()).hexdigest()==digest for name,digest in config['files'].items()):
        print('All pinned helper files already verified.')
        return
    local=os.environ.get('BUILD_BUNDLE_FILE','');archive=ROOT/'build-tools.zip'
    if local:
        shutil.copyfile(local,archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=config['sha256']:
            raise SystemExit('Local tool bundle checksum mismatch')
    else:
        token=os.environ.get('GITHUB_TOKEN','')
        if not token:raise SystemExit('A scoped read-only GitHub Actions token is needed for private build assets.')
        repository=config['source_repository']
        expected_prefix='https://api.github.com/repos/'+repository+'/releases/assets/'
        class ScopedRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,req,fp,code,msg,headers,newurl):
                target=urlsplit(newurl)
                if target.scheme!='https' or target.hostname not in {'api.github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'}:
                    raise ValueError('Unexpected build asset redirect')
                redirected=super().redirect_request(req,fp,code,msg,headers,newurl)
                if target.hostname!='api.github.com':redirected.remove_header('Authorization')
                return redirected
        opener=urllib.request.build_opener(ScopedRedirect())
        total=0
        with archive.open('wb') as output:
            for item in config['archives']:
                url=item['url']
                if not url.startswith(expected_prefix) or not url[len(expected_prefix):].isdigit():
                    raise SystemExit('Unapproved build asset URL')
                req=urllib.request.Request(url,headers={'Authorization':'Bearer '+token,'Accept':'application/octet-stream','User-Agent':'Windows-candidate-build'})
                digest=hashlib.sha256()
                with opener.open(req,timeout=120) as reply:
                    while block:=reply.read(1024*1024):
                        total+=len(block)
                        if total>2*1024**3:raise SystemExit('Build archive exceeds size limit')
                        digest.update(block);output.write(block)
                if digest.hexdigest()!=item['sha256']:raise SystemExit('Build asset checksum mismatch')
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=config['archive_sha256']:
            raise SystemExit('Combined build archive checksum mismatch')
    # Extract ONLY pinned vendor helper files. Never extract personal/runtime
    # data from a previously published application distribution.
    with zipfile.ZipFile(archive) as z:
        for relative,digest in config['files'].items():
            target=dest/relative
            if not target.resolve().is_relative_to(dest.resolve()) or '\\' in relative:
                raise SystemExit('Unsafe tool path')
            suffix='/'+config['source_subdir']+'/'+relative
            matches=[entry for entry in z.infolist() if not entry.is_dir() and (entry.filename==relative if local else entry.filename.endswith(suffix) or entry.filename==suffix.lstrip('/'))]
            if len(matches)!=1:raise SystemExit('Pinned tool missing or ambiguous: '+relative)
            content=z.read(matches[0])
            if hashlib.sha256(content).hexdigest()!=digest:raise SystemExit('Tool checksum mismatch: '+relative)
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
    archive.unlink()

if __name__=='__main__':
    import sys
    c=json.loads((ROOT/'release-config.json').read_text());app=c['asset_prefix'];version=c['version']
    # MediAsist's default release contract now delivers only a lightweight EXE;
    # PackPilot handles Windows Setup. Legacy Setup is explicit, not implicit.
    if app=='MediAsist' and '--legacy-setup' not in sys.argv[1:]:
        shell=shutil.which('pwsh') or shutil.which('powershell')
        if not shell:
            raise SystemExit('PowerShell required for MediAsist lightweight EXE build')
        run(shell,'-NoProfile','-ExecutionPolicy','Bypass','-File',
            str(ROOT/'build-windows.ps1'),'-Version',version)
        raise SystemExit(0)

    if '--lightweight' in sys.argv[1:]:
        os.environ['MEDIASIST_LIGHTWEIGHT_BUILD'] = '1'
    package_root=ROOT/"uygulama"
    (package_root/'update_config.py').write_text('CONFIG = '+repr(c)+'\n',encoding='utf-8')
    if os.environ.get('MEDIASIST_LIGHTWEIGHT_BUILD') != '1':
        dependency()
    if app=='MediAsist':
        manifest_path=ROOT/'paketleme/surum.json'
        manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['version']=version
        manifest['sources']={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'uygulama').rglob('*.py')) if '__pycache__' not in p.parts}
        manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        run(sys.executable,'-m','PyInstaller','--noconfirm','--clean','paketleme/MediAsist.spec')
        package=ROOT/'dist'
    elif app=='Mizansen':
        run(sys.executable,'scripts/download_models.py')
        run(sys.executable,'-m','PyInstaller','--noconfirm','--clean','Mizansen.spec')
        package=ROOT/'dist/Mizansen'
    else:
        entry='app.py' if app=='PlaylistStudio' else 'kanal_editor_v046.py'
        icon='assets/playlist-studio.ico' if app=='PlaylistStudio' else 'assets/kanal-i-zasyon.ico'
        extra=['--collect-all','tkinterdnd2'] if app=='Kanal-i-zasyon' else []
        run(sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed','--name',app,'--icon',icon,'--add-data','assets;assets',*extra,entry)
        package=ROOT/'dist'/app
    # Only compiler output goes into Setup. No databases, tokens, caches or user lists.
    banned={'credentials.json','token.json','token_preview.json','Dreamstar_Kanallari.json','theme_config.json','archive_workflow.json'}
    for f in package.rglob('*'):
        if f.is_file() and (f.name in banned or f.suffix.lower() in {'.db','.sqlite3','.wal','.shm'} or f.name.endswith(('-wal','-shm'))):
            raise SystemExit('Personal/runtime data in build output: '+f.name)
    compiler=os.environ.get('INNO_COMPILER') or shutil.which('ISCC.exe')
    if not compiler:
        candidates=[Path(os.environ.get(key,''))/folder/'ISCC.exe' for key in ['ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'] for folder in ['Inno Setup 6','Inno Setup 7','Programs/Inno Setup 6']]
        compiler=next((str(p) for p in candidates if p.is_file()),None)
    if not compiler: raise SystemExit('Inno Setup compiler is not installed.')
    run(compiler,'/DAppVersion='+version,'packaging/setup.iss')
    output=ROOT/'release';installer=output/f'{app}-{version}-Setup-x64.exe'
    if not installer.is_file():raise SystemExit('Expected installer missing')
    digest=hashlib.sha256(installer.read_bytes()).hexdigest()
    (output/(installer.name+'.sha256')).write_text(digest+'  '+installer.name+'\n',encoding='ascii')
    from ci_environment import build_commit,disposable_provider
    provenance={'app':app,'version':version,'commit':build_commit(),'ci_provider':disposable_provider() or 'local','sha256':digest,'signed':False,'publication':'blocked pending installer smoke/upgrade tests and offline release signature'}
    (output/'build-provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
    print(installer)
