import sys
from pathlib import Path
runtime=Path(__file__).resolve().parent.parent/'_runtime'
if not getattr(sys,'frozen',False) and runtime.is_dir(): sys.path.insert(0,str(runtime))
from update_config import CONFIG
from patch_runtime import bootstrap
bootstrap(CONFIG)
try:
    from ModernArayuz import main
except ImportError as exc:
    raise SystemExit('Arayüz bileşenleri yüklenemedi. MediAsist klasörünün tamamını birlikte tutun. '+str(exc))
if __name__=='__main__':
    if '--dogrula-hafif' in sys.argv:
        from PaketDogrulamaHafif import run
        sys.exit(run())
    if '--dogrula' in sys.argv:
        from PaketDogrulama import run
        sys.exit(run())
    sys.exit(main())

