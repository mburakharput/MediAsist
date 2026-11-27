# Windows paket kabulü

## Genel regresyon

Kaynak kökünde PowerShell ile çalıştır:

```powershell
.\Test-Tam-Regresyon.ps1 -Suite Full -InstallDependencies -TimeoutSeconds 180
```

Başlatıcı önce Python 3.13'ü, yoksa 3.14'ü seçer. Genel regresyon ve sonuç günlükleri için [TEST-YONETIMI.md](TEST-YONETIMI.md) belgesine bak.

## EXE ve Setup derlemesi

Yalnızca kaynak ağacının ayrı bir kopyasında çalıştır. `-Version` değerini `release-config.json` içindeki güncel sürümle değiştir.

```powershell
.\Test-Windows-Paketleme.ps1 -Version X.Y.Z -BuildExe
.\Test-Windows-Paketleme.ps1 -Version X.Y.Z -CompileSetup -ISCC "C:\Path\To\ISCC.exe"
```

Bu betik paket üretir; kurulum, imzalama veya yayın yapmaz. Kurulum/yükseltme/geri alma kontrolleri ayrı ve izole Windows ortamında, kullanıcı onayıyla yapılır.

## Bu kaynağın son doğrulaması

- Python 3.13 genel regresyonu: 214 grup başarılı (kullanıcı tarafında).
- Python 3.14 temizlik sonrası genel regresyonu: 214 grup / 923 test vakası başarılı.
- Başlatıcı sözleşme testleri temizlik sonrası Python 3.13 ve 3.14'te geçti.
- Gerçek EXE/Setup kurulumu ve medya kabulü henüz yapılmamıştır.
