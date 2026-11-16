# MediAsist — Windows EXE derlemesi

## Varsayılan hafif derleme

Proje kökünde PowerShell:

```powershell
.\build-windows.ps1 -Version 2026.10.28.2
```

Bu betik **Inno Setup çalıştırmaz**; ZIP veya kurulum EXE'si üretmez.
Hafif derleme, FFmpeg/FFprobe, MKVToolNix ve 7-Zip yürütülebilirlerini
uygulama içine koymaz.

Çıktı:

```text
dist/
  MediAsist.exe
  _internal/
    ...
```

`MediAsist.exe` dosyasını `_internal` klasöründen ayırmayın.
Ana EXE bilgisi proje kökündeki `windows-build.json` dosyasında
`"executable": "MediAsist.exe"` olarak kayıtlıdır.

Hafif sürüm, bilgisayardaki uygun FFmpeg/FFprobe, MKVToolNix ve 7-Zip
araçlarını veya daha önce MediAsist tarafından doğrulanmış ayrı bileşenleri
arayabilir. Eksik araçların otomatik indirilmesi **henüz etkin değildir**.
Bu nedenle bu araçları gerektiren medya işlemleri uygun araç yoksa
çalışmayabilir. Word isteğe bağlıdır.

Tam araçlı derleme için:

```powershell
.\build-windows.ps1 -Version 2026.10.28.2 -Tam
```

Bu seçenek eski tam paket davranışını korur; çıktı konumu yine doğrudan
`dist/MediAsist.exe` ve `dist/_internal/` şeklindedir.
Geniş testleri yerelde çalıştırmak için `-TestleriCalistir` parametresi
kullanılabilir.

## Ayrı isteğe bağlı ZIP paketleme

```powershell
py -3 paketleme/PaketiArsivle.py
```

Bu yardımcı yalnız `dist` içindeki derlemeyi
`release/MediAsist-<sürüm>-Bagimsiz-Windows-x64.zip` olarak arşivler.
ZIP içindeki kök doğrudan `MediAsist.exe` ve `_internal/` içerir.
Kullanıcı verileri veya geçici ZIP'ler dahil edilmez.

## Kurulum ve güncelleme

Inno Setup bu EXE derleme betiğinin **dışında**, ayrı mevcut
`packaging/setup.iss` ve CI kurulum yardımcılarıyla yönetilir.
Setup hazırlığı gerekiyorsa girdi olarak artık `dist/*` kullanılır.
Var olan Ed25519 güncelleme doğrulaması, kurulum yükseltme/geri alma
ve kişisel veri koruma işlevleri bu değişiklikle değiştirilmez.

İmza anahtarı, kişisel veri, kurulu uygulama veya kullanıcı veritabanına
bu derleme betiği yazmaz. Gerçek Windows derleme ve çalışma kabulü ayrıca
yapılmalıdır.
