from pathlib import Path
import sys

UYGULAMA_KLASORU = Path(__file__).resolve().parent
ANA_KLASOR = Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else UYGULAMA_KLASORU.parent
KAYNAK_KLASORU = Path(sys._MEIPASS) if getattr(sys,'frozen',False) else ANA_KLASOR
RAPOR_KLASORU = ANA_KLASOR / 'Raporlar'
OTURUM_KLASORU = ANA_KLASOR / 'Oturumlar'
