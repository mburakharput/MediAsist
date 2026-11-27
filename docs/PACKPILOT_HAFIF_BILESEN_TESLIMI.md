# MediAsist — Hafif bileşen kurulumu ve PackPilot teslimi

## Görev ayrımı

PackPilot yalnızca MediAsist Windows EXE/Setup paketini üretir. FFmpeg,
MKVToolNix ve 7-Zip indirilmesi, kurulu sistem aracı denetimi ve bileşen
kurulumu MediAsist'in kendi Bileşenler ve Sağlık Kontrolü ekranına aittir.
Kurulum sırasında indirme atlanabilir; uygulama sonradan açıldığında
eksik araçlar aynı ekrandan onay verilerek indirilebilir.

## Varsayılan hafif paket

- Proje kökünde: .\build-windows.ps1 -Version X.Y.Z.W
- Çıktı: dist/MediAsist.exe ve dist/_internal/.
- Bu komut Inno Setup çağırmaz; Setup oluşturma işlemi PackPilot'a aittir.
- İndirilen araçlar Program Files'a değil, yalnızca
  %LOCALAPPDATA%\MediAsist\components altına yerleştirilir.
- Windows sistem genelinde kurulum, PATH/registry değişikliği, kurucu EXE
  veya MSI çalıştırma yapılmaz.
- Var olan uyumlu sistem araçları bulunduğunda onları yeniden indirmeye gerek yoktur.

## Resmî indirme güvenliği

MedyaBilesenResmi.py yalnız sabit kaynak ve SHA-256 kayıtları bulunan
resmî 7z arşivlerini kullanıcı onayından sonra indirir:
- FFmpeg 9.0.2: Gyan.dev'in resmî Windows derlemesi.
- MKVToolNix 103.0: mkvtoolnix.download taşınabilir arşivi.
- 7-Zip 26.04: resmî 7-Zip Extra arşivi.

Arşivin SHA-256'sı ve seçilen üye dosyalarının ayrı SHA-256 değerleri
önceki doğrulanmış build-dependency.json kayıtlarıyla karşılaştırılır.
Arşivler uygulamanın kendi geçici işlem klasöründe açılır, dosyalar sürüm
uyumluluğuyla doğrulanır ve yalnız doğrulanan kalıcı dosyalar yerleştirilir.
Başarıdan veya hatadan sonra geçici indirme/arşiv dosyaları silinir.
Kullanıcının kendi seçtiği yerel ZIP'e dokunulmaz. Önceden kurulu ve
kullanıcı tarafından değiştirilmiş bileşen klasörleri üzerine yazılmaz.

Ortak yayın deposuna üç ayrı medya arşivi yüklemek GEREKMEZ.
Eski MedyaBilesenDagitim.py katalog/ZIP yayın üreticileri bu resmî
doğrudan indirme yolu için kullanılmaz.

## Kurulumda indirme isteğe bağlıdır

- Kurulum ekranı FFmpeg/FFprobe, MKVToolNix ve 7-Zip için **ön denetim**
  yapar. PATH ve sürüm uyumu kurulum sonrasında MediAsist içinde yeniden ölçülür.
- **Şimdi denetle ve indir:** MediAsist normal olarak kurulur. Ardından
  uygulama Bileşenler ekranını açar, eksik grupları listeler ve tek onayla
  resmi kaynaklardan sırayla indirip doğrulamayı teklif eder. İndirme
  başarısızlığı kurulumu başarısız yapmaz.
- **Kurulumdan sonra tamamla (varsayılan):** Hiçbir indirme başlamaz.
  Kullanıcı uygulama içindeki Bileşenler ekranından istediği zaman tamamlar.
- Tam paket, uygulama içine zaten konmuş medya araçları için ayrıca indirme önermez.
- PackPilot kendi Setup ekranını kullanıyorsa bu iki seçenek ve kesintisiz kurulum
  davranışı onun paketleme UI'ına da aktarılmalıdır. MediAsist tarafında
  `--bilesen-kurulum` başlangıç parametresi bu bağlantı için hazırdır.

## Yerel kabul testleri

1. Kurulumu bileşen indirmeden tamamla ve MediAsist'i başlat.
2. Bileşenler ve Sağlık Kontrolü ekranında eksik araçları kontrol et.
3. İndirmeyi reddet: hiçbir indirme veya dosya değişikliği olmamalı.
4. Kabul et: yalnız seçilen eksik grubun resmî arşivi inmeli;
   SHA-256, sürüm, işlev kontrolü geçmeli; geçici arşiv silinmeli.
5. Yeniden aç: aynı araçlar hazır görülmeli, tekrar indirme gerekmemeli.
6. RAR açma, FFmpeg ses çözümleme ve MKV gömme/çıkarma/başlık
   işlemlerini gerçek örneklerle dene.
7. Ağ kopması, bozuk arşiv, SHA uyuşmazlığı, eksik DLL, yanlış sürüm
   ve var olan bileşenleri koruma denetimlerini yap.

Hedefli testler:
    py -3 -m unittest discover -s tests -p test_official_media_install.py -v
    py -3 -m unittest discover -s tests -p test_media_component_staging.py -v
    py -3 -m unittest discover -s tests -p test_lightweight_component_integration.py -v
    py -3 -m unittest discover -s tests -p test_component_python_sources.py -v

Bu değişikliklerden sonra gerçek Windows EXE ve gerçek indirme/işlev
kabulü yapılmadan yayına hazır olduğu iddia edilmemelidir.
