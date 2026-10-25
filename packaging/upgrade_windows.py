"""CI-only installer preservation check. Never run against a personal Windows account."""
from pathlib import Path
import os,json,subprocess,tempfile,hashlib,uuid,ctypes
ROOT=Path(__file__).resolve().parents[1]
def main():
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('RUNNER_ENVIRONMENT')!='github-hosted':
        raise SystemExit('Installer testing requires a disposable GitHub-hosted runner.')
    c=json.loads((ROOT/'release-config.json').read_text(encoding='utf8'))
    app=c['asset_prefix'];version=c['version'];installer=ROOT/'release'/f'{app}-{version}-Setup-x64.exe'
    with tempfile.TemporaryDirectory(prefix='installer-upgrade-') as temp:
        directory=Path(temp)
        if not ctypes.windll.shell32.IsUserAnAdmin():raise RuntimeError('Disposable CI runner must support administrative installer tests')
        target=Path(os.environ.get('ProgramW6432',os.environ['ProgramFiles']))/(app+'-CI-'+uuid.uuid4().hex)
        if target.exists():raise RuntimeError('Test installation path already exists')
        def install(stage):
            result=subprocess.run([str(installer),'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/NOCLOSEAPPLICATIONS','/DIR='+str(target),'/LOG='+str(directory/(stage+'.log'))],timeout=300)
            if result.returncode!=0:raise RuntimeError('Installer did not complete: '+stage)
        install('initial')
        if not (target/(app+'.exe')).is_file() or not list(target.glob('unins*.exe')):
            raise RuntimeError('Installed application/uninstaller missing')
        if app=='MediAsist':
            import winreg
            label='.'.join(version.split('.')[1:])
            key_path=r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{56a9ea1b-5e25-4c9b-acf3-b576dda217d8}_is1'
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key_path,0,winreg.KEY_READ|winreg.KEY_WOW64_64KEY) as key:
                if winreg.QueryValueEx(key,'DisplayName')[0] != 'MediAsist '+label or winreg.QueryValueEx(key,'DisplayVersion')[0] != label:
                    raise RuntimeError('Installed application label is not the short version')
        marker=target/'synthetic-user-data.txt';marker.write_bytes(b'synthetic user data - preserve')
        appdata=Path(os.environ['LOCALAPPDATA'])/app
        appdata.mkdir(parents=True,exist_ok=True)
        profile_marker=appdata/'synthetic-preservation-check.txt';profile_marker.write_bytes(b'synthetic profile data')
        install('upgrade')
        if marker.read_bytes()!=b'synthetic user data - preserve' or profile_marker.read_bytes()!=b'synthetic profile data':
            raise RuntimeError('Synthetic data changed during upgrade')
        # Run the installed EXE using its real frozen self-check, with disposable data.
        result_file=directory/'installed-check.json'
        env=dict(os.environ,PYTHONUTF8='1',QT_QPA_PLATFORM='offscreen',LOCALAPPDATA=str(directory/'profile'))
        exe=target/(app+'.exe')
        if app=='MediAsist':command=[exe,'--dogrula',result_file,'--yalniz-dahili']
        elif app=='Mizansen':
            command=[exe,'--self-test'];env.update(MIZANSEN_DATA_DIR=str(directory/'data'),MIZANSEN_SELF_TEST_REPORT=str(result_file))
        elif app=='PlaylistStudio':command=[exe,'--data-dir',directory/'data','--smoke-test',result_file]
        else:command=[exe,'--smoke-test',result_file]
        run=subprocess.run(list(map(str,command)),cwd=directory,env=env,timeout=120,capture_output=True)
        if run.returncode or not result_file.is_file():raise RuntimeError('Installed app self-check failed')
        d=json.loads(result_file.read_text(encoding='utf8'))
        ok=d.get('ok') is True if app=='MediAsist' else all(d.get(k) is True for k in ['frozen','icon','image_model','face_model','exiftool','old_sources_hidden']) if app=='Mizansen' else d.get('status')=='ok' and d.get('version')==version if app=='PlaylistStudio' else d.get('channels')==0 and d.get('updater') is True and d.get('version')==version
        if not ok:raise RuntimeError('Installed self-check report failed')
        if app=='MediAsist' and not all((directory/'profile/MediAsist'/name).is_dir() for name in ['Ayarlar','Raporlar','Oturumlar']):raise RuntimeError('Fresh per-user data folders missing')
        if app=='PlaylistStudio' and not (directory/'data/library.sqlite3').is_file():raise RuntimeError('Fresh user database missing')
        if app=='Mizansen' and not (directory/'data/fotoarsiv.db').is_file():raise RuntimeError('Fresh user database missing')
        profile_marker.unlink()
        # The account is disposable; uninstall only our test installation.
        uninstall=next(target.glob('unins*.exe'))
        if subprocess.run([str(uninstall),'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART'],timeout=180).returncode:
            raise RuntimeError('Test uninstall failed')
        report=dict(app=app,version=version,commit=os.environ['GITHUB_SHA'],installer_sha256=hashlib.sha256(installer.read_bytes()).hexdigest(),initial_install=True,in_place_reinstall=True,synthetic_data_preserved=True,installed_startup=True,test_uninstall=True,program_files_install=True,admin_installer=True)
        (ROOT/'release/upgrade-check.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(app,'installer and in-place preservation check passed')
if __name__=='__main__':main()
