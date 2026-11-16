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
arayabilir. Eksik araçlar Bileşenler ve Sağlık Kontrolü ekranından **yalnızca
kullanıcı onayıyla** resmî kaynaklarından indirilir; doğrulanmış dosyalar
`%LOCALAPPDATA%\\MediAsist\\components` altında saklanır. İndirme için
Windows'a genel araç kurulumu veya yönetici izni gerekmez. İndirme hatası
uygulamanın açılmasını engellemez. Geçici arşivler silinir. Word isteğe bağlıdır.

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

## Kurulumda veya sonradan bileşen tamamlama

Mevcut `packaging/setup.iss` şablonunda olası eksikler kurulum ekranında
listelenir ve iki **isteğe bağlı** seçenek sunulur:

- **Şimdi denetle ve indir:** Setup tamamlandıktan sonra MediAsist
  `--bilesen-kurulum` ile Bileşenler ekranını açar; kullanıcı burada
  istediği eksik aracı seçip indirime ayrıca onay verir.
- **Kurulumdan sonra tamamla** (varsayılan): Setup normal tamamlanır,
  indirme yapılmaz. Kullanıcı istediği zaman MediAsist'in
  Bileşenler ve Sağlık Kontrolü ekranını açıp tamamlayabilir.

Setup'taki liste **ön denetimdir**: bilinen kurulum klasörlerini kontrol
eder. PATH, sürümler ve dosya bütünlüğü MediAsist açıldıktan sonra yeniden
doğrulanır. Eksik medya aracı Setup için hata değildir.

Not: EXE derleme betiği Setup üretmez. PackPilot kendi Setup'ını
hazırlıyorsa bu seçimleri onun arayüzüne aynı davranışla aktarmalıdır.
