"""Create a review-only public release from one successful build of this commit.

Run only through the manually dispatched workflow. Never publish or overwrite.
"""
from pathlib import Path
import hashlib,json,os,re,subprocess
ROOT=Path(__file__).resolve().parents[1]
def gh(*args,check=True):
    return subprocess.run(['gh',*args],cwd=ROOT,check=check,capture_output=True,text=True,encoding='utf-8')

def download():
    run_id=os.environ['BUILD_RUN_ID']
    if not re.fullmatch(r'[0-9]+',run_id):raise SystemExit('Invalid build run ID')
    repo=os.environ['GITHUB_REPOSITORY']
    run=json.loads(gh('api',f'repos/{repo}/actions/runs/{run_id}').stdout)
    if run.get('status')!='completed' or run.get('conclusion')!='success' or run.get('head_sha')!=os.environ['GITHUB_SHA'] or run.get('event')!='push' or run.get('head_branch')!='main':
        raise SystemExit('Use a successful main-branch push build of this exact commit')
    config=json.loads((ROOT/'release-config.json').read_text())
    application=config['tag_prefix'].removesuffix('-v')
    gh('run','download',run_id,'--repo',repo,'--name',application+'-windows-candidate','--dir','review-artifact')

def create_draft():
    config=json.loads((ROOT/'release-config.json').read_text())
    version=config['version'];prefix=config['asset_prefix'];tag=config['tag_prefix']+version
    if not re.fullmatch(r'\d+(?:\.\d+){1,3}',version):raise SystemExit('Invalid version')
    destination='mburakharput/uygulama-guncellemeleri'
    artifact=ROOT/'review-artifact'
    executables=[p for p in artifact.glob('*.exe') if p.is_file()]
    if len(executables)!=1:raise SystemExit('Expected exactly one Windows Setup executable in the reviewed artifact.')
    installer=executables[0];name=installer.name
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,119}\.exe',name,re.I) or '..' in name:
        raise SystemExit('Unsafe Windows Setup filename.')
    provenance=artifact/'build-provenance.json';checksum=artifact/(name+'.sha256')
    data=json.loads(provenance.read_text());digest=hashlib.sha256(installer.read_bytes()).hexdigest()
    if data.get('app')!=prefix or data.get('version')!=version or data.get('commit')!=os.environ['GITHUB_SHA'] or data.get('sha256')!=digest:
        raise SystemExit('Build provenance does not match this commit/installer')
    if checksum.read_text(encoding='ascii').strip()!=digest+'  '+name:
        raise SystemExit('Installer checksum file mismatch')
    if gh('release','view',tag,'--repo',destination,check=False).returncode==0:
        raise SystemExit('Release tag already exists; refusing to overwrite')
    notes=ROOT/'review-release-notes.md'
    notes.write_text(f'{prefix} {version} Windows kurulum adayı.\n\nBu bir inceleme taslağıdır; yayımlanmamıştır. Kurulum/yükseltme/veri koruması ve yayıncı imzası doğrulanmadan yayımlamayın.\n\nBu paket kişisel fotoğraf, katalog, yüz profili, kanal listesi veya oturum bilgisi içermez.\n',encoding='utf-8')
    # Only explicitly listed build outputs go to the public distribution repo.
    gh('release','create',tag,str(installer),str(checksum),str(provenance),'--repo',destination,'--draft','--title',f'{prefix} {version} — inceleme adayı','--notes-file',str(notes))

if __name__=='__main__':
    import sys
    if sys.argv[1:] == ['download']:download()
    elif sys.argv[1:] == ['draft']:create_draft()
    else:raise SystemExit('Use download or draft')
