# Çeviri bağlantısı — ilk aşama

Kullanıcının henüz sağlayıcı hesabı yok; önce bağlantı ekranı hazırlanır. Bu dal #43 üzerinden açılır ve onun ardından birleştirilir.

- Altyazı araçlarında Çeviri… düğmesi, uygulama içindeki bağlantı formunu açar. İki sütunda ortak araç alanında tek düğme görünür.
- Gemini ve Microsoft Translator seçilebilir. Anahtar gizlidir; Microsoft için isteğe bağlı kaynak bölgesi vardır. Sağlayıcı değiştirilince formdaki taslak değerler birbirine karışmaz.
- Oturumda tut yalnız açık pencerenin belleğini değiştirir; ayar dosyası, ortam değişkeni, günlük veya kaynak altyazı yazılmaz. Bilgileri unut bellekteki bağlantıyı temizler; Vazgeç önceki bağlantıyı korur. Form kapanınca taslak anahtar alanları temizlenir.
- Hesap oluşturma yardım düğmesi yalnız kullanıcı tıkladığında resmi sağlayıcı kılavuzunu açar.
- Ağ isteği, bağlantı sınaması, Çevir işlemi ve canlı kalite karşılaştırması bu aşamada uygulanmaz. Ücretsiz kota sağlayıcı hesabına bağlıdır; uygulama plan yükseltmez. Gizli anahtar sohbete, repoya veya teste gerçek değer olarak konulmaz.

## Sonraki aşama
Hesap hazır olduğunda Gemini ve Microsoft aynı sentetik diyalog/şarkı örneklerinde karşılaştırılacak. Çevir yalnız etkin sütunun seçili satırını hedefleyecek; zamanlar ve etiketler korunacak, eski sonuç yeni seçime uygulanmayacak, hata/kota durumunda ücretli sağlayıcıya otomatik geçilmeyecek. Kalite ve kota doğrulanmadan ücretsiz veya kesin doğru çeviri iddiası yok.

Resmi kurulum kaynakları:
- https://ai.google.dev/gemini-api/docs/api-key
- https://learn.microsoft.com/azure/ai-services/translator/create-translator-resource

Kurulu uygulama, kullanıcı dosyaları ve imza anahtarı değiştirilmez; paket/yayın yapılmaz.
