from Yollar import RAPOR_KLASORU
"""Ayrı Word oturumu, Türkçe sözlük kontrolü ve anlaşılır hata mesajları."""
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import json

TURKCE = 1055

class WordConnectionError(RuntimeError):
    pass

def explain_error(exc):
    if isinstance(exc, WordConnectionError):
        return str(exc)
    if isinstance(exc, ModuleNotFoundError) and getattr(exc, 'name', '') in ('pythoncom', 'win32com', 'win32com.client', 'pywintypes'):
        return 'Word bağlantı paketi eksik. Bu uygulamayı çalıştıran Python için: python -m pip install pywin32'
    code = getattr(exc, 'hresult', None)
    if code == -2147024891:
        return ('Windows bu oturumun Word erişimini engelledi. Paketi çıkardıktan sonra bilgisayarında BASLAT.cmd ile açıp '
                'Word Bağlantısını Kontrol Et düğmesini kullan. Sorun sürerse Word\'ü normal olarak bir kez açıp '
                'ilk kurulum/lisans ekranlarını tamamla ve uygulamayı tekrar başlat.')
    if code == -2147221164:
        return 'Masaüstü Microsoft Word bağlantısı bulunamadı. Word kurulumunu kontrol et; web sürümü yeterli değildir.'
    return f'Word denetimi tamamlanamadı: {exc}'

def verify_turkish(word):
    try:
        dictionary = word.Languages.Item(TURKCE).ActiveSpellingDictionary
        name = str(dictionary.Name).strip() if dictionary is not None else ''
    except Exception as exc:
        raise WordConnectionError('Word Türkçe yazım sözlüğüne erişilemiyor. Word > Dosya > Seçenekler > Dil bölümünde Türkçe yazım denetimini yükleyip yeniden dene.') from exc
    if not name:
        raise WordConnectionError('Word Türkçe yazım sözlüğü yüklü değil. Word dil ayarlarından Türkçe yazım denetimini yükle.')
    try:
        correct = bool(word.CheckSpelling(Word='merhaba', IgnoreUppercase=False, MainDictionary=name))
        incorrect = bool(word.CheckSpelling(Word='zzqxyzzqxyzzqxy', IgnoreUppercase=False, MainDictionary=name))
    except Exception as exc:
        raise WordConnectionError('Türkçe sözlük bulundu, fakat örnek yazım denetimi çalışmadı. Word dil ve yazım denetimi ayarlarını kontrol et.') from exc
    if not correct or incorrect:
        raise WordConnectionError('Türkçe yazım denetimi örnek kontrolü beklenen sonucu vermedi; hatasız denetim sonucu olarak kabul edilmedi. Word dil ayarlarını kontrol et.')
    return {'word_surumu': str(word.Version), 'turkce_dil_kodu': TURKCE,
            'turkce_sozluk': name, 'ornek_yazim_denetimi': 'başarılı'}

@contextmanager
def word_session():
    word = None
    initialized = False
    primary_error = False
    try:
        import pythoncom
        from win32com.client import DispatchEx
        pythoncom.CoInitialize()
        initialized = True
        word = DispatchEx('Word.Application')
        word.Visible = False
        word.DisplayAlerts = 0
        details = verify_turkish(word)
        yield word, details
    except Exception as exc:
        primary_error = True
        raise WordConnectionError(explain_error(exc)) from exc
    finally:
        try:
            if word is not None:
                try:
                    word.Quit()
                except Exception as exc:
                    if not primary_error:
                        raise WordConnectionError('Denetim tamamlandı, fakat ayrı Word oturumu kapatılamadı. Word pencerelerini kontrol et.') from exc
        finally:
            if initialized:
                pythoncom.CoUninitialize()

def diagnose():
    result = {'tarih': datetime.now().isoformat(timespec='seconds'), 'basarili': False}
    try:
        with word_session() as (_, details):
            result.update(details)
        result['basarili'] = True
        result['aciklama'] = 'Word bağlantısı ve Türkçe yazım denetimi hazır.'
    except Exception as exc:
        result['aciklama'] = explain_error(exc)
    return result

def save_diagnostic(result):
    folder = RAPOR_KLASORU
    folder.mkdir(exist_ok=True)
    path = folder / ('Word_Baglanti_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.json')
    with path.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return path

if __name__ == '__main__':
    result = diagnose()
    print(result['aciklama'])
    print('Kontrol raporu:', save_diagnostic(result))
    raise SystemExit(0 if result['basarili'] else 1)
