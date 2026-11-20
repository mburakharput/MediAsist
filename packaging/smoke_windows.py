"""Start frozen apps using isolated, disposable data; never install into a user profile."""
from pathlib import Path
import tempfile,subprocess,json,os
ROOT=Path(__file__).resolve().parents[1]
if __name__=='__main__':
    config=json.loads((ROOT/'release-config.json').read_text());app=config['asset_prefix']
    report=ROOT/'release/startup-check.json';report.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=app+'-startup-') as directory:
        scratch=Path(directory);result_file=scratch/'result.json'
        env=dict(os.environ,PYTHONUTF8='1',QT_QPA_PLATFORM='offscreen',LOCALAPPDATA=str(scratch/'profile'))
        if app=='MediAsist':
            lightweight=(ROOT/'dist/_internal/lightweight-media.json').is_file()
            command=([ROOT/'dist/MediAsist.exe','--dogrula-hafif',result_file]
                     if lightweight else
                     [ROOT/'dist/MediAsist.exe','--dogrula',result_file,'--yalniz-dahili'])
        elif app=='Mizansen':
            command=[ROOT/'dist/Mizansen/Mizansen.exe','--self-test'];env.update(MIZANSEN_DATA_DIR=str(scratch/'data'),MIZANSEN_SELF_TEST_REPORT=str(result_file))
        elif app=='PlaylistStudio':
            command=[ROOT/'dist/PlaylistStudio/PlaylistStudio.exe','--data-dir',scratch/'data','--smoke-test',result_file]
        else:
            command=[ROOT/'dist/Kanal-i-zasyon/Kanal-i-zasyon.exe','--smoke-test',result_file]
        result=subprocess.run([str(x) for x in command],cwd=scratch,env=env,timeout=120,capture_output=True,text=True,encoding='utf-8',errors='replace')
        if result.returncode or not result_file.is_file():
            print('Frozen startup exit code:', result.returncode, flush=True)
            if result_file.is_file():
                failure=json.loads(result_file.read_text(encoding='utf-8'))
                print('Frozen verification failure:', json.dumps({key:failure.get(key) for key in ('error','header_height','ui_scale','qt_style','frozen','pages')},ensure_ascii=False),flush=True)
            else:
                print('Frozen verification report was not created.',flush=True)
                print('Process output:', result.stdout[-4000:], result.stderr[-4000:],flush=True)
            raise SystemExit('Frozen application startup check failed')
        data=json.loads(result_file.read_text(encoding='utf-8'))
        passed=(data.get('ok') is True and (not lightweight or (data.get('mode')=='lightweight' and data.get('component_panel') is True and data.get('py7zr') is True)) if app=='MediAsist' else all(data.get(k) is True for k in ['frozen','icon','image_model','face_model','exiftool','old_sources_hidden']) if app=='Mizansen' else data.get('status')=='ok' and data.get('version')==config['version'] if app=='PlaylistStudio' else data.get('channels')==0 and data.get('updater') is True and data.get('version')==config['version'])
        if not passed:raise SystemExit('Frozen startup report did not pass the required checks')
        # Public-safe evidence excludes local paths, user settings and logs.
        from ci_environment import build_commit
        report.write_text(json.dumps(dict(app=app,version=config['version'],commit=build_commit(),isolated_startup=True),indent=2)+'\n')
        print(app,'isolated frozen startup passed')
