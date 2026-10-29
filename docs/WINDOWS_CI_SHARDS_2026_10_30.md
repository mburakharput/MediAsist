# Bölünmüş Windows kabul akışı — 30 Ekim 2026

Önceki 17579955868 işi, uygulama testleri sürerken iki saatlik sınırda başarısız bitti. Medya DLL ve video çözücü kontrolü ile tamamlanan testler geçti; EXE/kurulum kabulü tamamlanmadı.

Yeni akış aynı aday sürüm 2026.10.28.2 için bir plan işi, dört bağımsız test işi ve bir kurulum kabul işi içerir. 74 kaynak testi dosyası ve 7 güncelleyici testi dosyası tam olarak bir gruba atanır. Çift editör, bütünleşik arayüz ve gelişmiş stüdyo gibi ağır dosyalar ölçülen/tahmini ağırlıklarla dağıtılır.

Plan, gerçek GitLab commit'ini, GitHub uygulama girdisi tabanını, her test dosyasının SHA256'sını ve daha önce medya kontrolünden geçen Microsoft imajının digest'ini içerir. Her grup yalnız kendi dosyalarını ayrı Python süreçlerinde, geçici veri dizinlerinde çalıştırır. Testlerin deleteLater ile kapatılmasını istediği Qt nesneleri her test sonunda temizlenir. Bu mekanizma gerçek Qt ile her Windows test işinin başında ayrıca kontrol edilir; performans kazancı henüz ölçülmemiştir.

Her testten sonra JSON ve JUnit yazılır. Dosya başına en fazla 45 dakika, bir test grubu için 80 dakika vardır. Süre aşımı veya eksik rapor başarılı sayılmaz. Bekleme sırasında ilerleme, üç dakikada bir Python iş parçacığı dökümü ve Windows imajı hazırlanırken disk/CPU ölçümleri kaydedilir. Üç saatlik iş sınırından önce raporların yüklenebilmesi için alt adımlarda daha kısa sınırlar uygulanır.

Kurulum işi dört grubun tamamını needs ile bekler. Ayrıca dört grubun aynı plan ve commit'e ait, eksiksiz, atlanmamış ve başarılı sonuçlarını yeniden doğrular. Tek grup eksikse compiler/build başlatılmaz. Geçen gruplar aynı pipeline içinde korunur; başarısız grup veya yalnız kurulum işi ayrı tekrar edilebilir. Başka commit veya pipeline planının başarılı sonuçları taşınmaz.

Kurulum kabulü: aday EXE derleme, açılış, kurulum/yeniden kurulumda sentetik veri koruma, ardından geçici test anahtarlı yama yaşam döngüsü. Aday kurulum çıktısı test anahtarlı paketten önce ayrı saklanır. Yayın veya main birleştirme yapılmaz.

Her bağımsız Windows işi ayrı geçici VM kullanır ve kendi imajını hazırlar; ortak bir Windows imaj önbelleği varmış gibi davranılmaz. Önceki 49 dakikalık imaj hazırlığı bu işlerin zaman bütçesine dahil edilmiştir.

Yerel doğrulama: planın kapsaması/tekilliği, farklı kaynak/commit, eksik veya bozuk grup, atlanmış test, gerçek başarılı/başarısız alt süreç ve süre aşımı davranışlarını kapsayan 7 test geçti. İç ve dış PowerShell sözdizimleri doğrulandı. Yeni tam Windows kabulü henüz geçmiş sayılmaz.


## Çalıştırma ve kota durumu

ci_diag girdisinin varsayılanı plan'dır: yalnız küçük plan/güvence kontrolü çalışır. acceptance seçimi 1 plan + 4 test + 1 kurulum işi oluşturur. storage yalnız kapasite kontrolüdür.

İlk altı işli pipeline 3006345760, GitLab'ın 88/400 compute dakikası kaldığı uyarısı görülünce durduruldu. Dört test işi ve kurulum işi henüz Created durumundayken iptal edildi; Windows imajlarını indirmeye başlamadılar. Plan işi de pipeline iptaliyle durduruldu. Bu koşu başarılı kabul sonucu değildir.

Hafif doğrulama pipeline'ı: https://gitlab.com/mediasist-builds/mediasist-windows-probe/-/pipelines/3006359447
GitLab commit 133d5ac59548f24f943bf93c57c73481ba0f49ee; yalnız windows_plan işi 17593236003 oluşturuldu. İş 5 dakika 19 saniyede PASSED: 7 güvence testi uzakta da geçti, plan.json ve tanılama raporları artifact olarak saklandı. Son kota bildirimi 78/400 dakikadır. Tam kabul için bu kota yetersizdir; yalnız dört imaj hazırlığı önceki gözlenen sürede yaklaşık 196 compute dakikası ister. Ek satın alma veya hesap/erişim değişikliği yapılmadı.
