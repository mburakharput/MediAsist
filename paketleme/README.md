# Windows taşınabilir sürümü

Python 3.10+ 64 bit ile proje kökünde:

```powershell
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm paketleme/MediAsist.spec
```

Sonuç: `dist/MediAsist-Tasinabilir/MediAsist.exe`.

EXE ve `_internal` klasörü birlikte tutulur; hedef bilgisayarda Python gerekmez. Word denetimi için Word/Türkçe sözlük, teknik analiz için ffprobe ve MKV işlemleri için MKVToolNix ayrıca gereklidir. Bu sürüm Windows'un yerleşik ICU kitaplıklarını kullanır; başka araçlardan gelen uyumsuz ICU DLL'leri pakete alınmaz.

Kod değiştiğinde EXE tekrar derlenmelidir. Ayarlar/raporlar/oturumlar EXE'nin yanında, kaynaklar `_internal` içinde bulunur. Kullanıcı verileri ve eski V24 bu derlemeye eklenmez. Normal geliştirme için `python -B uygulama/Baslat.py` kullanılabilir.
