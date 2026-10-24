# MediAsist: GitHub merkezli sürüm hazırlığı

Kaynak özel repoda kalır; kurulumlar `mburakharput/uygulama-guncellemeleri` içinde yayımlanır. Aday sürüm: 2026.10.24.7.

Windows akışı önce testleri çalıştırır, PyInstaller ile uygulamayı ve Inno Setup ile kullanıcı başına kurulumu oluşturur. Sonuç yalnız GitHub Actions artifact olarak saklanır. Bu akış release yayımlamaz; token veya yayınlama yetkisi istemez.

## Etkinleştirme için kalan doğrulamalar

1. Yardımcı araçlar, bu özel repodaki mevcut yayımlanmış uygulama paketinden sabit asset kimliği, parça/ZIP SHA-256 ve tek tek araç dosyası özetleriyle doğrulanarak alınır. Yalnız `build-dependency.json` izin listesindeki araç dosyaları çıkarılır. Actions kendi kısa ömürlü, salt okunur iş tokenını kullanır; token uygulamaya konmaz. Bu nedenle manifestte belirtilen eski temel release, yeni bağımsız araç kaynağı hazırlanmadan silinmemelidir. Yeni oluşturulmuş Build tools taslakları kullanılmaz ve uygulama sürümü olarak yayımlanmaz.
2. Temiz Windows hesabında açılış, dosya yolları ve eski sürüm üzerine kurulum/kaldırma testi yapın; kişisel ayar ve katalogların korunduğunu doğrulayın. Gerçek kişisel arşivle test yapmayın.
3. Taslaktaki Setup EXE'yi indirip kendi bilgisayarınızda imzalayın: `python packaging/release_signing.py sign --key-file <özel anahtar> --installer MediAsist-<sürüm>-Setup-x64.exe --app MediAsist --tag-prefix MediAsist-v`. Komut `MediAsist-<sürüm>-manifest.json` ve `.json.sig` dosyalarını üretir; ikisini de aynı taslağa yükleyin. Özel anahtar (`keygen` ile repo dışında üretilir) kaynak kodda, GitHub'da, Actions'ta veya pakette tutulmaz; yedeğini güvenli yerde saklayın. Kaybolursa kurulu uygulamalar yeni sürümü kabul etmez ve yeni anahtarlı bir Setup'ın elle kurulması gerekir. Açık anahtar `release-config.json` ve `update_config.py` içinde aynı kalmalıdır; Windows'un ilk kurulumdaki "bilinmeyen yayıncı" uyarısı kalabilir.
4. Uygulama, imzalı kaydı kendi içindeki açık anahtarla doğrular; imza, ad, sürüm, boyut veya SHA-256 uyuşmazsa indirme/kurulum başlamaz. İlk kez güncelleyici içeren sürüm mevcut eski EXE'lere kendiliğinden eklenmez; bir defa kurulum gerekir.
5. Yalnız incelenmiş Setup EXE, SHA-256, imzalı kayıt (`manifest.json` ve `.sig`) ve kişisel bilgi içermeyen sürüm notlarını açık repoda `MediAsist-v2026.10.24.7` etiketiyle release taslağına ekleyin. Asset adı `MediAsist-2026.10.24.7-Setup-x64.exe` olmalıdır. Taslak/yayımlanmamış sürümler uygulamada görünmez. Manuel onaydan sonra yayımlayın.

Güncelleyici uygulamaya özgü etiketleri süzer, sürüm düşürmez, HTTPS adresini ve dosya boyutunu doğrular, SHA-256 ile imzalı kaydı kontrol eder. Kullanıcının Güncelleştir onayından sonra doğrulanmış kurulum hazırlanır. Uygulama mevcut kaydetme/kapatma korumaları üzerinden kapanır; bağımsız kurulum yardımcısı eski işlemin gerçekten bitmesini bekler, SHA-256'yı imzalı değerle tekrar doğrular, kullanıcıya ait aynı kurulum dizinini sessizce günceller ve uygulamayı yeniden açar. Devam eden işlem veya iptal edilmiş kapatma durumunda kurulum başlamaz. Taşınabilir/kaynaktan çalışan kopyalar sessizce kurulu uygulamaya dönüştürülmez; ilk Setup kurulumu gerekir. Ayar/katalog/oturum dosyaları kurulum paketine alınmaz. Mevcut veri konumları korunmuştur.

## Otomatik inceleme taslağı

`Prepare reviewed release draft` akışı yalnız main üzerinde elle başlatılır. Bu commit'in başarılı main-push derlemesinin run ID'sini ister; başka commit, PR derlemesi veya başarısız çıktı reddedilir. Artifact adı, uygulama, sürüm, commit ve SHA-256 yeniden doğrulanır. Mevcut release'in üzerine yazılmaz; yalnız Setup EXE, SHA-256 ve yapılandırılmış derleme kaydı açık dağıtım reposunda **yayımlanmamış taslağa** eklenir. Akış hiçbir zaman yayımlama işlemi yapmaz.

Bunun için özel kaynak reposunun Actions secrets alanına `PUBLIC_RELEASE_TOKEN` adıyla, yalnız `mburakharput/uygulama-guncellemeleri` reposunda Contents okuma/yazma yetkisi olan bir dağıtım yetkisi kullanıcı tarafından tanımlanmalıdır. Bu oturumda yeni erişim anahtarı oluşturulmadı. Anahtar uygulamaya, kaynak dosyalara veya sohbet mesajına konmaz. Kaynak deposunun varsayılan iş tokenı salt okunur kalır.

## Ana menü ve yeni sürüm bildirimi

Kurulu uygulama açılıştan kısa süre sonra ve açık kaldığı sürece altı saatte bir arka planda sürüm denetler. Aynı yeni sürüm oturum başına yalnız bir kez bildirilir; ana menüde Güncellemeler → Güncelleştir görünür. İnternet hatası veya yeni sürüm olmaması otomatik kontrolde ileti kutusu açmaz. Elle Güncellemeleri kontrol et seçeneği sonucu kullanıcıya gösterir. Kaynak/test çalıştırmalarında kendiliğinden ağ isteği başlatılmaz.
