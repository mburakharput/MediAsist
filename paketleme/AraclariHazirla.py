"""Build-time copy of installed, unmodified portable tools and their notices."""
from pathlib import Path
import hashlib,json,shutil,subprocess

ROOT=Path(__file__).resolve().parents[1]
DEST=ROOT/'paketleme'/'araclar'

def version_line(command):
    """Read an installed tool's reported version; never guess package versions."""
    result = subprocess.run(command, check=True, capture_output=True, text=True,
                            encoding='utf-8', errors='replace', timeout=20)
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError('Sürüm bilgisi okunamadı: ' + str(command[0]))
    return lines[0]


def main():
    ffmpeg_command=shutil.which('ffmpeg')
    ffprobe_command=shutil.which('ffprobe')
    if not ffmpeg_command or not ffprobe_command:
        raise FileNotFoundError('FFmpeg ve FFprobe PATH üzerinde bulunmalı.')
    ffmpeg=Path(ffmpeg_command).resolve()
    ffprobe=Path(ffprobe_command).resolve()
    mkv=Path(r'C:\Program Files\MKVToolNix')
    seven=Path(r'C:\Program Files\7-Zip')
    sources=[(ffmpeg,'ffmpeg/ffmpeg.exe'),(ffprobe,'ffmpeg/ffprobe.exe'),
             (ffmpeg.parent.parent/'LICENSE','ffmpeg/LICENSE'),(ffmpeg.parent.parent/'README.txt','ffmpeg/README.txt'),
             (mkv/'mkvmerge.exe','mkvtoolnix/mkvmerge.exe'),(mkv/'mkvpropedit.exe','mkvtoolnix/mkvpropedit.exe'),(mkv/'mkvextract.exe','mkvtoolnix/mkvextract.exe'),
             (mkv/'doc/COPYING.txt','mkvtoolnix/COPYING.txt'),(mkv/'doc/README.txt','mkvtoolnix/README.txt'),
             (seven/'7z.exe','7zip/7z.exe'),(seven/'7z.dll','7zip/7z.dll'),(seven/'License.txt','7zip/License.txt'),(seven/'readme.txt','7zip/readme.txt')]
    versions = {
        'FFmpeg': version_line([str(ffmpeg), '-version']),
        'FFprobe': version_line([str(ffprobe), '-version']),
        'MKVToolNix': version_line([str(mkv/'mkvmerge.exe'), '--version']),
        '7-Zip': version_line([str(seven/'7z.exe'), 'i']),
    }
    for source,relative in sources:
        if not source.is_file():raise FileNotFoundError(f'Paketleme kaynağı yok: {source}')
        target=DEST/relative;target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists() or hashlib.sha256(target.read_bytes()).digest()!=hashlib.sha256(source.read_bytes()).digest():shutil.copy2(source,target)
    shutil.copytree(mkv/'doc/licenses',DEST/'mkvtoolnix/licenses',dirs_exist_ok=True)
    # Record the actual installed versions, not stale fixed numbers.
    notices = (
        'MediAsist ile kullanılan değiştirilmemiş yardımcı araçlar\\n\\n'
        + versions['FFmpeg'] + '\\n' + versions['FFprobe'] + '\\n'
        + 'Derleme ve kaynak bilgileri: ffmpeg/README.txt ve ffmpeg/LICENSE\\n'
        + 'https://www.gyan.dev/ffmpeg/builds/\\n\\n'
        + versions['MKVToolNix'] + '\\n'
        + 'Lisanslar: mkvtoolnix/COPYING.txt ve mkvtoolnix/licenses/\\n'
        + 'https://mkvtoolnix.download/sources.html\\n\\n'
        + versions['7-Zip'] + '\\n'
        + 'Lisans: 7zip/License.txt\\n'
        + 'https://www.7-zip.org/download.html\\n\\n'
        + 'Araçlar ayrı süreçler olarak çalışır; kaynağa dahil edilmez.\\n'
    )
    (DEST/'KAYNAKLAR.txt').write_text(notices, encoding='utf8')
    files={p.relative_to(DEST).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(DEST.rglob('*')) if p.is_file() and p.name!='bilesenler.json'}
    (DEST/'bilesenler.json').write_text(json.dumps(dict(schema=1,files=files),ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('Araç paketi hazır:',sum((DEST/relative).stat().st_size for relative in files)//(1024*1024),'MB')

if __name__=='__main__':main()
