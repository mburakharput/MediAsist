"""Build-time copy of installed, unmodified portable tools and their notices."""
from pathlib import Path
import hashlib,json,shutil,subprocess

ROOT=Path(__file__).resolve().parents[1]
DEST=ROOT/'paketleme'/'araclar'

def main():
    ffmpeg=Path(shutil.which('ffmpeg') or '').resolve()
    ffprobe=Path(shutil.which('ffprobe') or '').resolve()
    mkv=Path(r'C:\Program Files\MKVToolNix')
    seven=Path(r'C:\Program Files\7-Zip')
    sources=[(ffmpeg,'ffmpeg/ffmpeg.exe'),(ffprobe,'ffmpeg/ffprobe.exe'),
             (ffmpeg.parent.parent/'LICENSE','ffmpeg/LICENSE'),(ffmpeg.parent.parent/'README.txt','ffmpeg/README.txt'),
             (mkv/'mkvmerge.exe','mkvtoolnix/mkvmerge.exe'),(mkv/'mkvpropedit.exe','mkvtoolnix/mkvpropedit.exe'),(mkv/'mkvextract.exe','mkvtoolnix/mkvextract.exe'),
             (mkv/'doc/COPYING.txt','mkvtoolnix/COPYING.txt'),(mkv/'doc/README.txt','mkvtoolnix/README.txt'),
             (seven/'7z.exe','7zip/7z.exe'),(seven/'7z.dll','7zip/7z.dll'),(seven/'License.txt','7zip/License.txt'),(seven/'readme.txt','7zip/readme.txt')]
    for source,relative in sources:
        if not source.is_file():raise FileNotFoundError(f'Paketleme kaynağı yok: {source}')
        target=DEST/relative;target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists() or hashlib.sha256(target.read_bytes()).digest()!=hashlib.sha256(source.read_bytes()).digest():shutil.copy2(source,target)
    shutil.copytree(mkv/'doc/licenses',DEST/'mkvtoolnix/licenses',dirs_exist_ok=True)
    (DEST/'KAYNAKLAR.txt').write_text('''MediaSist ile kullanılan değiştirilmemiş yardımcı araçlar

FFmpeg / FFprobe: 9.0.2 full build, GPL v3
Derleme ve kaynak bilgileri: ffmpeg/README.txt ve ffmpeg/LICENSE
https://www.gyan.dev/ffmpeg/builds/
https://github.com/FFmpeg/FFmpeg/commit/946fcce07b

MKVToolNix: 103.0
Lisanslar: mkvtoolnix/COPYING.txt ve mkvtoolnix/licenses/
Kaynak kod: https://mkvtoolnix.download/sources.html

7-Zip: 26.04
Lisans: 7zip/License.txt (LGPL ve belirtilen ek koşullar)
Kaynak kod: https://www.7-zip.org/download.html

Bu araçlar ayrı süreçler olarak çalışır; kaynak kodları MediaSist koduna
kopyalanmamıştır. Sürüm bilgileri ve orijinal lisanslar aynı pakette tutulur.
''',encoding='utf8')
    files={p.relative_to(DEST).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(DEST.rglob('*')) if p.is_file() and p.name!='bilesenler.json'}
    (DEST/'bilesenler.json').write_text(json.dumps(dict(schema=1,files=files),ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('Araç paketi hazır:',sum((DEST/relative).stat().st_size for relative in files)//(1024*1024),'MB')

if __name__=='__main__':main()
