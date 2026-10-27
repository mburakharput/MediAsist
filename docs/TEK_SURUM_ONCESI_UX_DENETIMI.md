# MediAsist — tek paket öncesi eksik ve UX denetimi

Denetim temeli: `main` @ `92feb209a14e911a762978610aeb313920142be6` (27 Ekim 2026). Bu belge hata doğrulama raporu değil; kaynak koddan saptanan riskler, kullanıcı ekran görüntülerindeki sorunlar ve test gereksinimleri ayrı işaretlenir. Kişisel dosyalar üzerinde işlem yapılmaz.

## P0 — sürümden önce doğrulanması gerekenler
- [ ] **Ana dal bütünleşik Windows CI:** PR #32/#33/#34 birleştirilmesi sonrası `Windows candidate` koşusu #40582205488 tamamlansın ve sonucu incelensin.
- [ ] **Açık PR değerlendirmesi:** #22, #24, #27, #28, #29, #31 ve #36; son `main` ile kod tekrarı/çatışma, test ve tamamlanma durumuna göre gözden geçirilsin. Eski kodlu PR'lar doğrudan birleştirilmesin.
- [ ] **Güncelleme güvenliği:** korunan `update_ui.py`/bootstrap değişiklikleri için küçük yama değil tam kurulum; imzalı manifest, SHA-256, yükseltme ve yeniden kurulumda sentetik kullanıcı verisi koruması kontrol edilsin.

## P1 — doğrulanmış kullanıcı ekranı şikayetleri / arayüz denetimi
- [x] **İndirme düğmesi taşması:** `update_ui.py` indirme etiketi kısaltıldı, MB ayrıntısı tooltip'e alındı (#32).
- [x] **Alt menü hizası ve güncellemenin en altta olması:** `ModernArayuz.py` (#32).
- [x] **Tekrarlı video düğmesi/satırı:** `VideoOnizleme.py`, `ModernArayuz.py` (#32).
- [ ] **Dar ekran ve yüksek DPI görsel testi:** `ModernArayuz.py` sabit 190 px sidebar ve 280 px profil paneli, `ModernModuller.py` 320 px profil paneli; dar pencere, 125–200% ölçek ve iki tema ile sığma/erişilebilirlik doğrulansın. *Koddan risk tespiti, taşma henüz bu sürümde tekrar üretilmedi.*
- [ ] **Altyazı Stüdyosu düzenleme alanı:** video/efekt/satır işlemleri için tek çalışma bölgesi, sağ araçların katlanması, ayrık açıklamasız alt kontrollerin gözden geçirilmesi. `ModernArayuz.py`, `AssDisAktarim.py`, `CompactFormatMenu.py`; PR #24/#27/#29/#31'e bağımlılıkları kontrol et.
- [ ] **MKV işlemleri:** #33 ile adlandırma ve üst yerleşim değişti; `MKVDisAktarimEkrani.py` ayrı seçim/çıktı iletişimleri ve dosya kuyruğuyla görev akışı yeniden test edilsin. Tam sekmeli tasarım henüz doğrulanmadı.
- [ ] **Arşiv önizlemesi:** #34 ile sütun adları netleşti; kaynak/hedef tam yol karşılaştırması, dar sütunda metin taşması, çakışma/geri alma senaryoları sentetik örneklerde test edilsin. `ModernModuller.py`, `YerindeArsiv.py`.
- [ ] **İsimlendirme profilleri:** ayrı duran ayarların anlaşılır gruplar/katlanabilir bölümlere taşınması; mevcut profillerin bozulmaması ve önizleme sonucunun canlı güncellenmesi doğrulansın.
- [ ] **Kurtarma geçmişi:** #36 okuma odaklı arama getiriyor ancak birleşik işlem merkezini, başarı/hata filtrelerini, görev kuyruğunu veya her tür eylemde geri almayı sağlamıyor. Geri alma yalnız doğrulanabilir günlük planlarına uygulanmalı.

## P2 — ortak kalite ve yayın kararı
- [ ] Hatalı/boş seçim, sonradan silinmiş kaynak, okunamayan video, büyük altyazı, kesintiye uğrayan indirme için hata/ilerleme mesajlarını bir örneklemle gözden geçir.
- [ ] Fare/klavye gezinme, odak göstergesi, tooltip, açık/koyu tema, uzun Türkçe metinler ve yüksek DPI ekran görüntüsü kontrolleri.
- [ ] Her PR için hızlı ilgili test; tüm işler bitince `main` üzerinde tek kapsamlı Windows test + sentetik yeniden kurulum/başlatma kontrolü.
- [ ] **Tek yayın:** yeni sürüm etiketi ancak bütün çıkış ölçütleri karşılandıktan sonra; EXE ve SHA-256, yerel özel anahtarla imzalı manifest, beş doğru MediAsist varlığı. Taslak hazır olsa bile erken yayımlama yok.

### Notlar
- Kaynak kodda çok sayıda `QMessageBox` çağrısı mevcut; bunların hepsi hata değildir, iş akışını kesen gereksiz pencereler kullanıcı testiyle belirlenmelidir.
- #32/#33/#34 `main`'e alınmıştır. #36 CI başarılı olsa da birleştirme gerektirir.
- Bu rapor bütün maddelerin giderildiğini söylemez; yayın öncesi tek tek kapatılacak kapsam listesidir.
