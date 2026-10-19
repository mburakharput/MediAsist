# Build with installed requirements; dependencies are collected, not vendored in Git.
from pathlib import Path

root=Path(SPECPATH).parent
a=Analysis(
    [str(root/'uygulama'/'Baslat.py')],
    pathex=[str(root/'uygulama')],
    binaries=[],
    datas=[(str(root/'tasarim'),'tasarim'),(str(root/'uygulama'/'Sozluk'),'Sozluk'),(str(root/'uygulama'/'OnarmaOnizleme.py'),'.')],
    hiddenimports=['PySide6.QtMultimedia','pythoncom','pywintypes','win32com.client','win32timezone'],
    hookspath=[],hooksconfig={},runtime_hooks=[],excludes=[],noarchive=False,
)
# Qt 6.12 uses Windows' ICU forwarding DLLs. A Git/toolchain ICU with
# version-suffixed exports is incompatible and must not shadow the OS DLL.
a.binaries=[entry for entry in a.binaries if not Path(entry[0]).name.lower().startswith(('icuuc','icuin','icudt'))]
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='MediAsist',debug=False,
        bootloader_ignore_signals=False,strip=False,upx=False,console=False,
        disable_windowed_traceback=False)
coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='MediAsist-Tasinabilir')
