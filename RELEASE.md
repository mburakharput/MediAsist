# MediAsist: GitHub merkezli sürüm hazırlığı

Kaynak özel repoda kalır; kurulumlar `mburakharput/uygulama-guncellemeleri` içinde yayımlanır. Aday sürüm: 2026.10.24.5.

Windows akışı önce testleri çalıştırır, PyInstaller ile uygulamayı ve Inno Setup ile kullanıcı başına kurulumu oluşturur. Sonuç yalnız GitHub Actions artifact olarak saklanır. Bu akış release yayımlamaz; token veya yayınlama yetkisi istemez.

## Etkinleştirme için kalan doğrulamalar

1. Yardımcı araçlar, bu özel repodaki mevcut yayımlanmış uygulama paketinden sabit asset kimliği, parça/ZIP SHA-256 ve tek tek araç dosyası özetleriyle doğrulanarak alınır. Yalnız `build-dependency.json` izin listesindeki araç dosyaları çıkarılır. Actions kendi kısa ömürlü, salt okunur iş tokenını kullanır; token uygulamaya konmaz. Bu nedenle manifestte belirtilen eski temel release, yeni bağımsız araç kaynağı hazırlanmadan silinmemelidir. Yeni oluşturulmuş Build tools taslakları kullanılmaz ve uygulama sürümü olarak yayımlanmaz.
2. Temiz Windows hesabında açılış, dosya yolları ve eski sürüm üzerine kurulum/kaldırma testi yapın; kişisel ayar ve katalogların korunduğunu doğrulayın. Gerçek kişisel arşivle test yapmayın.
3. Kurulum dosyasını Windows tarafından güvenilen yayıncı sertifikasıyla imzalayın. İzin verilen sertifika parmak izlerini `update_config.py` ve `release-config.json` içinde aynı tutun. Boş liste veya geçersiz imza otomatik indirme/kurulumu engeller. İmzalama anahtarı kaynak kodda veya pakette tutulmaz.
4. İmzalamadan sonra SHA-256 özetini yeniden hesaplayın. İlk kez güncelleyici içeren sürüm mevcut eski EXE'lere kendiliğinden eklenmez; bir defa kurulum gerekir.
5. Yalnız incelenmiş Setup EXE, SHA-256 ve kişisel bilgi içermeyen sürüm notlarını açık repoda `MediAsist-v2026.10.24.5` etiketiyle release taslağına ekleyin. Asset adı `MediAsist-2026.10.24.5-Setup-x64.exe` olmalıdır. Taslak/yayımlanmamış sürümler uygulamada görünmez. Manuel onaydan sonra yayımlayın.

Güncelleyici uygulamaya özgü etiketleri süzer, sürüm düşürmez, HTTPS adresini ve dosya boyutunu doğrular, SHA-256 ile Windows yayıncı imzasını kontrol eder. Kullanıcı onayıyla etkileşimli kurulum açar; sessiz kurulum veya zorla uygulama kapatma yapmaz. Ayar/katalog/oturum dosyaları kurulum paketine alınmaz. Mevcut veri konumları korunmuştur.
