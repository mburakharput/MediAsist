# Build with installed requirements; dependencies are collected, not vendored in Git.
from PyInstaller.utils.hooks import collect_submodules, collect_data_files
from pathlib import Path
import os

root=Path(SPECPATH).parent
lightweight = os.environ.get('MEDIASIST_LIGHTWEIGHT_BUILD') == '1'
if not lightweight and not (root/'paketleme'/'araclar'/'bilesenler.json').is_file():
    raise RuntimeError('Önce python paketleme/AraclariHazirla.py çalıştırın.')
a=Analysis(
    [str(root/'uygulama'/'Baslat.py')],
    pathex=[str(root/'uygulama')],
    binaries=[],
    datas=([(str(root/'paketleme'/'lightweight-media.json'),'.')] if lightweight else [(str(root/'paketleme'/'araclar'),'araclar')]) + [(str(root/'tests'/'fixtures'/'rar'/'single.rar'),'verification'),(str(root/'uygulama'/'_vendor'/'rarfile-LICENSE.txt'),'licenses'),(str(root/'paketleme'/'surum.json'),'.'),(str(root/'tasarim'),'tasarim'),(str(root/'uygulama'/'Sozluk'),'Sozluk'),(str(root/'uygulama'/'OnarmaOnizleme.py'),'.'),(str(root/'uygulama'/'IslemUyarlari.py'),'.'),(str(root/'uygulama'/'SrtBicimi.py'),'.')],
    hiddenimports=collect_submodules('py7zr') + ['PySide6.QtSvg','PySide6.QtMultimedia','pythoncom','pywintypes','win32com.client','win32timezone'],
    hookspath=[str(root/"paketleme"/"hooks")],hooksconfig={},runtime_hooks=[],excludes=[],noarchive=False,
)
# Qt 6.12 uses Windows' ICU forwarding DLLs. A Git/toolchain ICU with
# version-suffixed exports is incompatible and must not shadow the OS DLL.
a.binaries=[entry for entry in a.binaries if not Path(entry[0]).name.lower().startswith(('icuuc','icuin','icudt'))]
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='MediAsist',debug=False,
        bootloader_ignore_signals=False,strip=False,upx=False,console=False,
    disable_windowed_traceback=False,icon=str(root/'tasarim'/'MediAsist.ico'),
    version=os.environ.get('MEDIASIST_EXE_VERSION_RESOURCE') or None)
# Flat dist layout: dist/MediAsist.exe + dist/_internal/...
coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='.')
