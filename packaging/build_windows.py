from pathlib import Path
import json,os,hashlib,urllib.request,zipfile,subprocess,shutil
ROOT=Path(__file__).resolve().parents[1]

def run(*args): subprocess.run(args,cwd=ROOT,check=True)

def dependency():
    info=ROOT/'build-dependency.json'
    if not info.exists():return
    config=json.loads(info.read_text());dest=ROOT/config['destination']
    local=os.environ.get('BUILD_BUNDLE_FILE','')
    temp=ROOT/'build-tools.zip'
    if local:
        shutil.copyfile(local,temp)
    else:
        url=os.environ.get('BUILD_BUNDLE_URL','')
        if not url.startswith('https://github.com/mburakharput/') or '/releases/download/' not in url:
            raise SystemExit('Set BUILD_BUNDLE_URL to the reviewed dependency ZIP release asset. See RELEASE.md.')
        urllib.request.urlretrieve(url,temp)
    if hashlib.sha256(temp.read_bytes()).hexdigest()!=config['sha256']:raise SystemExit('Dependency bundle checksum mismatch')
    with zipfile.ZipFile(temp) as z:
        for e in z.infolist():
            path=dest/e.filename
            if not path.resolve().is_relative_to(dest.resolve()) or '\\' in e.filename:raise SystemExit('Unsafe bundle path')
        z.extractall(dest)
    temp.unlink()

if __name__=='__main__':
    import sys
    c=json.loads((ROOT/'release-config.json').read_text());app=c['asset_prefix'];version=c['version']
    dependency()
    if app=='MediAsist':
        run(sys.executable,'-m','PyInstaller','--noconfirm','--clean','paketleme/MediAsist.spec')
        package=ROOT/'dist/MediAsist-Tasinabilir'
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
    provenance={'app':app,'version':version,'commit':os.environ.get('GITHUB_SHA','local-unverified'),'sha256':digest,'signed':False,'publication':'blocked pending installer smoke/upgrade tests and publisher signature'}
    (output/'build-provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
    print(installer)
