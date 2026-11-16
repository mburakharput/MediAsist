# MediAsist — PackPilot hafif bileşen teslimi

Bu talimat yalnız MediAsist içindir. Kaynak deposu mburakharput/MediAsist, yayın deposu mburakharput/uygulama-guncellemeleri.

## Hafif derleme sözleşmesi

- Varsayılan komut: .\build-windows.ps1 -Version X.Y.Z.W
- Çıktı: dist/MediAsist.exe ve dist/_internal/.
- Inno Setup ve Setup EXE üretimi bu komutta yoktur. Bunlar PackPilot tarafından yapılır.
- Kurulu/uyumlu FFmpeg, MKVToolNix ve 7-Zip kullanılır. Eksik medya araçları için bileşen yükleme kullanıcı onayına bağlıdır.
- Bileşen Merkezi: Sistem araçlarını denetle; Doğrulanmış ZIP yükle; Eksik bileşenleri tamamla.
- Yerel ZIP her dosyanın sabit SHA-256 değeriyle denetlenir. Yönetilmeyen veya değiştirilmiş dizin korunur.
- Çevrimiçi indirme ancak paket içine gömülü, onaylanmış ve gerçek ZIP adresleri içeren PINNED_CATALOG ile çalışır. Katalog şu anda boş olduğundan çevrimiçi indirme kapalıdır.

## PackPilot üretimi ve yayın ön koşulları

1. Doğrulanmış build-dependency.json dosyalarına uygun paketleme/araclar içeriğini hazırla; lisansları ve her dosya SHA-256 değerini koru.
2. py -3 packaging/build_component_bundles.py komutuyla üç ZIP ve review-candidates.json oluştur.
3. Üç ZIP'i ortak yayın deposunda onay bekleyen taslak yayına yükle; dosyaların tam isim, boyut, SHA-256 ve lisanslarını doğrula. Onaysız yayın yapma.
4. Yayımlanacak URL'leri doğruladıktan sonra şu komutla sabit katalog adayı üret:
   py -3 packaging/create_component_catalog.py --bundles-dir component-bundles --tag MediAsist-vX.Y.Z.W --output uygulama/MedyaBilesenDagitim.py
5. Katalog kaynak değişikliğini aynı dal/PR ile izle, yeniden derle ve Windows testlerini çalıştır. Bu araç imzalama veya yayın yapmaz.
6. Son kurulumu PackPilot üretir. Ed25519 imzalı güncelleyici, kimlik, sürüm, SHA-256, boyut, geri alma, sağlık kontrolü ve kişisel veri koruması devam eder.

## Yerelde hedefli testler

PowerShell'de repo kökünde:
    $tests = @('test_media_component_discovery.py','test_media_component_compatibility.py','test_media_component_staging.py','test_media_component_center.py','test_media_component_bundles.py','test_media_component_local_import.py','test_component_release_catalog.py','test_lightweight_component_integration.py','test_lightweight_media_runtime.py','test_lightweight_build_contract.py','test_packpilot_media_handoff.py','test_flat_dist_archive.py')
    foreach ($test in $tests) {
      py -3 -m unittest discover -s tests -p $test -v
      if ($LASTEXITCODE -ne 0) { throw "Test başarısız: $test" }
    }
    py -3 packaging/pr_tests.py --all
    if ($LASTEXITCODE -ne 0) { throw 'Geniş regresyon başarısız' }
    py -3 -m unittest discover -s update_tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Güncelleme testleri başarısız' }

Gerçek Windows kabulü: EXE açılışı, FFmpeg ses analizi, RAR açma, MKV ekleme/çıkarma/başlık, bulunamayan araç uyarısı, bağlantı kesintisi, bozuk ZIP, kurulum/yeniden kurulum ve veri koruma.

ÖNEMLİ: Kod ve test dosyaları eklenmiş olsa da bu son değişikliklerin yerel Windows kabulü ve çevrimiçi ZIP yayını henüz yapılmadı. Tamamlanmış sayılmamalıdır.
