# MediAsist: özel kaynak, açık kurulum dağıtımı

Sürüm: 2026.10.24.8. Kaynak özel repoda tutulur; yalnız Setup, dosya özeti, imzalı sürüm kaydı ve kişisel bilgi içermeyen doğrulama raporları mburakharput/uygulama-guncellemeleri reposuna gönderilir.

## Güven ve imzalama

Windows yayıncı sertifikası kullanılmaz. Kurulumun adı, uygulama, sürüm, etiketi, boyutu ve SHA-256 değeri Ed25519 imzalı kayda bağlanır. Doğrulama libsodium/PyNaCl ile yapılır; uygulama yalnız içine yerleştirilmiş açık anahtara güvenir. Anahtar ağdan alınmaz. İmza eksik/hatalıysa, başka uygulamaya aitse veya sürüm düşürüyorsa kurulum engellenir. İlk Windows kurulumunda bilinmeyen yayıncı uyarısı kalabilir.

Özel anahtar Git, Actions veya uygulamaya konmaz. Çevrimdışı imzalama:
python packaging/release_signing.py sign --key-file <güvenli-dosya> --installer MediAsist-2026.10.24.8-Setup-x64.exe --app MediAsist --tag-prefix MediAsist-v

Komut açık anahtar, uygulama ve sürümü kaynak ayarlarıyla karşılaştırır; manifest.json ve manifest.json.sig üretir. Mevcut anahtar değiştirilmez. Anahtar yedeği ayrı güvenli yerde tutulmalıdır. Kaybolursa yeni anahtarlı Setup'ın elle kurulması gerekir.

## Derleme ve inceleme

Windows Actions testleri, frozen açılışını ve yalnız geçici GitHub-hosted Windows hesabında gerçek ilk kurulum/aynı paketle yerinde yeniden kurulum/veri koruma/kaldırma kontrolünü çalıştırır. Bu kontrol farklı eski sürümden gerçek kullanıcı verisi geçişinin yerine geçmez. Kullanıcının gerçek verileri testte kullanılmaz. Bağımlılık manifestindeki temel araç release'leri korunur.

Prepare reviewed release draft akışı, aynı commit'in başarılı main-push build run ID'sini doğrular. PUBLIC_RELEASE_TOKEN yalnız açık dağıtım reposu Contents okuma/yazma yetkisiyle kullanılmalıdır. Akış sadece yayımlanmamış taslak oluşturur. İmzalı kayıt ve imza dosyası çevrimdışı hazırlanıp aynı taslağa eklenir. Bütün dosyalar tekrar doğrulanmadan yayımlanmaz. Kişisel veri, anahtar ve yerel günlükler yüklenmez.

## Kullanım

İlk yeni Setup bir kez elle yüklenir. Ardından kurulu uygulama açılıştan sonra ve altı saatte bir denetler. Yeni sürümde bilgi verir; Güncellemeleri kontrol et yalnız sonuç gösterir. Güncelleştir paketi doğrular, mevcut kaydetme ve çalışan iş kontrolleri üzerinden kapanır, kurulum yardımcısı uygulamanın bitmesini bekler ve dosyayı değiştirmeye kapalı tutarak son boyut/özet denetimini yapar. Başarılı kurulumdan sonra uygulama yeniden açılır. Zorla kapatma ve Windows'u zorla yeniden başlatma yapılmaz.

Kaynaktan çalıştırmada requirements-build.txt bağımlılıklarını yükleyin.

## Program Files kurulumu

Sürüm 2026.10.24.9: varsayılan kurulum Program Files altındadır ve kurulum/güncelleme Windows yönetici onayı ister. Uygulama normal kullanıcı haklarıyla çalışır. Kullanıcı verileri program dosyalarından ayrıdır; kaldırma ve yeniden kurulum bu verileri silmez. Eski kullanıcı başına kurulumdan geçişte yeni Setup bir kez elle yüklenmelidir. Eski kurulumu elle farklı dizine taşımayın. İlk kurulumdan sonra kişisel veri ve açılış kontrol edilmeden eski masaüstü klasörlerini kaldırmayın.
