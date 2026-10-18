from pathlib import Path

UYGULAMA_KLASORU = Path(__file__).resolve().parent
ANA_KLASOR = UYGULAMA_KLASORU.parent
RAPOR_KLASORU = ANA_KLASOR / 'Raporlar'
OTURUM_KLASORU = ANA_KLASOR / 'Oturumlar'
