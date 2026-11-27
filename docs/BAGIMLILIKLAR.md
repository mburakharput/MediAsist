# Python bağımlılıkları

Uygulama bağımlılıkları `requirements.txt` içinde; tam Windows test/build ortamının gereksinimleri `requirements-build.txt` içindedir.

Önceki `ffsubsync` paket sabitlemesi PyPI'da bulunmadığından, kullanılan FFT hizalayıcısı `uygulama/MediAsistFFT.py` içine taşınmıştır. Bu nedenle `ffsubsync` ve `auditok` doğrudan gereksinim değildir. Sayısal dizi işlemleri ve WebRTC VAD bağımlılıkları requirements dosyalarında açıkça tanımlıdır.

Test ortamı hazırlığı için:

```powershell
.\Test-Tam-Regresyon.ps1 -InstallDependencies
```
