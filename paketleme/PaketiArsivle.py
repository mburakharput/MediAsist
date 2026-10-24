"""Archive only the clean build, never the user's settings, reports or media."""
from pathlib import Path
import hashlib,json,zipfile

ROOT=Path(__file__).resolve().parents[1]
BUNDLE=ROOT/'dist'/'MediAsist-Tasinabilir'

def main():
    version=json.loads((ROOT/'paketleme/surum.json').read_text(encoding='utf8'))['version']
    if not (BUNDLE/'MediAsist.exe').is_file() or not (BUNDLE/'_internal/araclar/bilesenler.json').is_file():
        raise RuntimeError('Önce bağımsız paketi derleyin ve doğrulayın.')
    (BUNDLE/'BASLANGIC.txt').write_text('''MediaSist

ZIP içindeki klasörü tamamen çıkarıp MediAsist.exe dosyasını açın.
_internal klasörünü EXE'nin yanında tutun.
Python, FFmpeg, MKVToolNix, WinRAR veya 7-Zip kurulması gerekmez.
Dahili Türkçe denetim Word olmadan çalışır. Word ile ek denetim isteğe bağlıdır.
Çevrimiçi yapım/bölüm aramaları internet bağlantısı gerektirir.
Ayarlarınız ve raporlarınız bu klasörde saklanır.
Lisanslar ve kaynak bilgileri: _internal/araclar/KAYNAKLAR.txt
''',encoding='utf-8-sig')
    target=ROOT/'dist'/f'MediAsist-{version}-Bagimsiz-Windows-x64.zip'
    temp=target.with_suffix('.zip.tmp')
    with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as archive:
        for path in sorted(BUNDLE.rglob('*')):
            if path.is_file():archive.write(path,Path(BUNDLE.name)/path.relative_to(BUNDLE))
    temp.replace(target)
    h=hashlib.sha256()
    with target.open('rb') as stream:
        for chunk in iter(lambda:stream.read(4*1024*1024),b''):h.update(chunk)
    target.with_suffix('.zip.sha256').write_text(h.hexdigest()+'  '+target.name+'\n',encoding='ascii')
    print(str(target));print('Boyut:',round(target.stat().st_size/(1024*1024),1),'MB')

if __name__=='__main__':main()
