"""Read-only checks for optional app and media component availability."""

def installation_checks():
    """Read-only availability checks; do not start Word or install anything."""
    import sys
    import struct
    import importlib.util
    from BilesenYollari import (
        find_tool, bundled_only, lightweight_build, bundled_path,
        find_group_tools, GROUP as TOOL_GROUP,
    )
    from MedyaBilesenleri import GROUPS as MEDIA_GROUPS
    frozen=bool(getattr(sys,'frozen',False));light=lightweight_build();rows=[]
    names=('ffmpeg','ffprobe','mkvmerge','mkvpropedit','mkvextract','7z')
    bundled={name:bundled_path(name) for name in names}
    external={}
    if light and not bundled_only():
        for group in MEDIA_GROUPS:
            group_names=[name for name in names if TOOL_GROUP[name]==group]
            if any(not bundled[name] for name in group_names):
                external[group]=find_group_tools(group)
    resolved={name: (str(bundled[name]) if bundled[name] else
                    external.get(TOOL_GROUP[name],{}).get(name) if light else
                    find_tool(name)) for name in names}
    resolve_tool=resolved.get
    rows.append(('Çalışma ortamı','Pakete dahil' if frozen else 'Geliştirme ortamı','Uygulamayı çalıştırma','Python kurulması gerekmez.' if frozen else 'Kaynak koddan çalıştırılıyor.',sys.executable))
    for name,usage in [('ffmpeg','Ses çözümleme ve otomatik senkron'),('ffprobe','Video bilgilerini okuma'),('mkvmerge','MKV ses/altyazı düzenleme ve gömme'),('mkvpropedit','MKV iç başlıklarını eşitleme'),('mkvextract','MKV içindeki parçaları çıkarma'),('7z','ZIP/RAR arşivlerini açma')]:
        path=resolve_tool(name)
        if bundled[name]:source='Pakete dahil'
        elif path:source='Harici bileşen' if light else 'Sistemde bulundu'
        else:source='Bileşen eksik' if light else 'Paket eksik'
        rows.append((name,source,
                     usage,'Ek kurulum gerekmez.' if path else
                     ('Sistemde uyumlu araç bulunamadı. Doğrulanmış ZIP yükle seçeneğini kullanın.' if light
                      else 'MediAsist paketini eksiksiz yeniden açın.'),path or ''))
    try:
        from OnarmaOnizleme import COMMON_WORDS,ACCENT_POOL
        local_ready=bool(COMMON_WORDS and ACCENT_POOL)
    except Exception:local_ready=False
    rows.append(('Dahili Türkçe denetim','Hazır' if local_ready else 'Paket eksik','Word olmadan yerel yazım ve SRT inceleme','İnternet ve Word gerekmez.' if local_ready else 'Sözlük dosyalarını içeren MediaSist paketini yeniden açın.',''))
    try:bridge=importlib.util.find_spec('win32com.client') is not None
    except (ImportError,ValueError):bridge=False
    rows.append(('Word bağlantı paketi','Pakete dahil' if bridge and frozen else 'Hazır' if bridge else 'İsteğe bağlı','Word ile Türkçe denetim',
                 'Word varsa ek denetim kullanılabilir.' if bridge else 'Dahili Türkçe denetim kullanılabilir.',''))
    registered=False
    if sys.platform=='win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,r'Word.Application\CLSID'):registered=True
        except OSError:pass
    rows.append(('Microsoft Word / Türkçe sözlük','İsteğe bağlı · test edilebilir' if registered else 'İsteğe bağlı · kurulu değil',
                 'Word ile Türkçe denetim','Ek Word denetimi içindir; temel Türkçe denetim Word olmadan çalışır.',''))
    try:video=importlib.util.find_spec('PySide6.QtMultimedia') is not None
    except (ImportError,ValueError):video=False
    rows.append(('Video önizleme','Bileşen bulundu' if video else 'Bileşen eksik','Altyazı videosunu oynatma',
                 'Oynatma, seçtiğiniz videoyla doğrulanır.' if video else 'MediaSist paketini eksiksiz yeniden açın.',''))
    try:
        from OtomatikSenkron import tools as sync_tools
        sync_tools(resolver=resolve_tool);sync_status='Hazır';sync_help='Yerel ses analizi ve güvenli SRT çıktısı.'
    except Exception as exc:sync_status='Kontrol gerekli';sync_help=str(exc)
    rows.append(('Otomatik senkron',sync_status,'Toplu altyazı ses uyumu kontrolü',sync_help,''))
    from RarArsiv import tools
    rar_tools=tools(resolver=resolve_tool);full=rar_tools['unrar'] or rar_tools['sevenzip'];fallback=rar_tools['bsdtar']
    rows.append(('RAR açıcı','Hazır' if full else 'Sınırlı destek' if fallback else 'Bulunamadı','RAR içindeki bölüm/altyazıları okuma','Hazır' if full else 'RAR bileşenini içeren MediaSist paketini yeniden açın.',full or fallback or ''))
    return rows
