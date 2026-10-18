import sys
from pathlib import Path
runtime=Path(__file__).resolve().parent.parent/'_runtime'
if runtime.is_dir(): sys.path.insert(0,str(runtime))
try:
    from ModernArayuz import main
except ImportError as exc:
    raise SystemExit('Arayüz bileşeni bulunamadı. ZIP dosyasının tamamını çıkarın. '+str(exc))
if __name__=='__main__': sys.exit(main())
