# MediaSist bağımsız Windows paketi

Kullanıcı için:

1. ZIP dosyasını yazma izniniz olan bir klasöre tamamen çıkarın.
2. `MediAsist.exe` dosyasını çalıştırın. `_internal` klasörünü EXE'nin yanında tutun.
3. Python, FFmpeg, MKVToolNix, WinRAR veya 7-Zip kurmanız gerekmez.
4. Türkçe yazım için Altyazı Stüdyosu > Yazım ve onarım > SRT seç ve yerel denetle seçeneğini kullanın. Word ile ek denetim isteğe bağlıdır.

Medya işlemleri ve yerel yazım denetimi çevrimdışıdır. TMDB, TVmaze ve IMDb gibi çevrimiçi aramalar internet bağlantısı ister.

Ayarlar, raporlar ve inceleme oturumları EXE'nin yanında saklanır. Güncelleme paketi kullanıcı arşivlerini veya kişisel ayarları içermez. Mevcut kurulum güncellenirken bu klasörler korunur.

Paketlenen araçlar `_internal/araclar` içindedir; lisanslar, sürümler ve kaynak bağlantıları bu klasörün `KAYNAKLAR.txt` dosyasında bulunur. Araçlar ayrı süreçler olarak kullanılır. Word programa dahil edilmez.

Geliştirici için:

```powershell
python -m pip install -r requirements-build.txt
python -B paketleme/AraclariHazirla.py
python -B -m PyInstaller --noconfirm --distpath dist --workpath build paketleme/MediAsist.spec
python -B paketleme/PaketiArsivle.py
```

`AraclariHazirla.py`, geliştirme bilgisayarındaki araçları, orijinal lisanslarını ve SHA-256 dökümünü `paketleme/araclar` içine hazırlar. Bu adım son kullanıcı tarafından çalıştırılmaz. Bileşen sürümleri değişirse kaynak/lisans bilgileri de güncellenmelidir.

Windows kurulum dosyası oluşturmak için Inno Setup 6 kurun ve uygulama paketini önce derleyin. Ardından proje kökünde:

```powershell
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" paketleme/MediAsist-Setup.iss
```

Kurulum dosyası `dist/MediAsist-2026.10.24.4-Setup-x64.exe` konumunda oluşur. Uygulama yalnızca geçerli Windows kullanıcısı için `%LocalAppData%\Programs\MediAsist` altına kurulur; yönetici izni gerekmez. Başlat menüsü kısayolu eklenir, masaüstü kısayolu isteğe bağlıdır. Kurulum paketi temiz `dist/MediAsist-Tasinabilir` klasöründen alınır; kullanıcı ayarları ve raporları pakete eklenmez. Aynı klasöre güncelleme kurulurken installer tarafından oluşturulmamış kullanıcı dosyaları silinmez.

Doğrulama:

```powershell
MediAsist.exe --dogrula sonuc.json --yalniz-dahili
```

Bu seçenek sistem araçlarını ve Word çağrılarını engeller; paket içindeki araçlarla gerçek ses çözümleme, RAR açma, MKV gömme/çıkarma/iz adı düzenleme ve dahili Türkçe denetim yapar. Yalnız üretilen deneme dosyalarını kullanır. Mevcut sonuç dosyasının üzerine yazmaz.

Normal geliştirmede `python -B uygulama/Baslat.py` kullanılabilir. Kaynak sürüm paket araçlarını önce kullanır; yoksa geliştirme bilgisayarının araçlarına dönebilir. Derlenmiş sürüm yalnız paket araçlarını kullanır.
