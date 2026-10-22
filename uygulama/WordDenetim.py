from Yollar import RAPOR_KLASORU
"""Dizi Adlandirici - Word destekli guvenli Turkce altyazi denetimi.
Sadece rapor yazar; SRT dosyalarini degistirmez.
Gereksinim: Windows, Microsoft Word masaustu, pywin32.
"""
import bisect
import csv
import json
from time import perf_counter
import re
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

TURKCE = 1055
TIME_LINE = re.compile(r'^\s*\d{1,3}:\d{2}:\d{2}[,.]\d{3}\s*-->\s*\d{1,3}:\d{2}:\d{2}[,.]\d{3}(?:\s+.*)?$')
CREDIT = re.compile(r'^(?:çeviri|çeviren|tercüme|senkron|senkronizasyon|altyazı hazırlayan)\s*[:：-]\s*[^\n]{2,70}$', re.I)
OUTPUT_COLUMNS = ['dosya', 'blok', 'zaman', 'kategori', 'ifade', 'oneriler', 'altyazi']

class InspectionCancelled(RuntimeError):
    pass


def read_srt(path):
    from SrtBicimi import decode
    return decode(path.read_bytes())[0]


def parse_srt(path):
    raw = read_srt(path).replace('\r\n', '\n').replace('\r', '\n').strip()
    result = []
    for ix, chunk in enumerate(re.split(r'\n\s*\n', raw), 1):
        lines = chunk.splitlines()
        pos = 1 if lines and lines[0].strip().isdigit() else 0
        if pos >= len(lines) or not TIME_LINE.fullmatch(lines[pos]):
            raise ValueError(f'{path.name}: {ix}. blok zaman satırı hatalı')
        text = '\n'.join(lines[pos + 1:]).strip()
        result.append({'num': int(lines[0].strip()) if pos else ix, 'time': lines[pos].strip(), 'text': text})
    return result


def flat_text(value):
    value = re.sub(r'<[^>]+>', '', value)
    value = re.sub(r'\{\\[^}]*\}', '', value)
    return ' '.join(value.split()).strip()


def add_row(rows, file, cue, category, phrase, suggestions=''):
    rows.append({'dosya': str(file), 'blok': cue['num'], 'zaman': cue['time'],
                 'kategori': category, 'ifade': phrase, 'oneriler': suggestions,
                 'altyazi': flat_text(cue['text'])})


def paragraph_starts(texts):
    # Word offsets count UTF-16 code units, including surrogate pairs.
    starts, offset = [], 0
    for text in texts:
        starts.append(offset)
        offset += len(text.encode('utf-16-le')) // 2 + 1
    return starts


def spelling_skip_reason(review, cue_index, phrase):
    phrase = phrase.strip()
    if not phrase:
        return ''
    cue = review.cues[cue_index]
    matches = list(re.finditer(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)',cue.text))
    if len(matches) != 1:
        return ''
    start,end = matches[0].span()
    if review.name_span(cue_index,start,end):
        return 'protected'
    if any(p.cue == cue_index and p.decision == 'Otomatik' and p.category != 'Otomatik cümle başı büyük harf' and p.start <= start and p.end >= end for p in review.proposals):
        return 'automatic'
    if any(p.cue == cue_index and p.start == start and p.end == end
           and p.category == 'Ekli şapkalı sözcük — bağlam kontrolü' for p in review.proposals):
        return 'accent_candidate'
    return ''


def inspect_file(word, file, progress=None, cancelled=None, metrics=None, detailed_grammar=False, review=None):
    started = perf_counter()
    metrics = metrics if metrics is not None else {}
    metrics.update(file=str(file), suggestion_requests=0, suggestion_cache_hits=0, skipped_suggestions={}, detailed_grammar=bool(detailed_grammar))
    stage_started = started
    stage_name = 'SRT hazırlığı'
    stages = {}
    def stage(name):
        nonlocal stage_started, stage_name
        now = perf_counter()
        stages[stage_name] = stages.get(stage_name,0) + now-stage_started
        stage_name, stage_started = name, now
    def finish():
        stage('Bitti')
        metrics.update(total_seconds=round(perf_counter()-started,3),
                       stages_seconds={key:round(value,3) for key,value in stages.items()})
    def notify(message):
        if cancelled is not None and cancelled():
            raise InspectionCancelled('Word denetimi durduruldu; bu dosyanın eksik sonuçları kaydedilmedi.')
        if progress is not None:
            progress(message)
    notify('SRT blokları okunuyor')
    cues = parse_srt(file)
    if review is None:
        from OnarmaOnizleme import Review
        review = Review.load(file)
    if review.path != Path(file).resolve() or review.raw != Path(file).read_bytes():
        raise ValueError('Denetim kaynağı değişmiş; SRT dosyasını yeniden seçin.')
    cue_indices = {(cue.number,cue.time,flat_text(cue.text)):i for i,cue in enumerate(review.cues)}
    rows = []
    usable = []
    for cue in cues:
        text = flat_text(cue['text'])
        if not text:
            continue
        if CREDIT.fullmatch(text):
            add_row(rows, file, cue, 'ÇEVİRMEN İMZASI - TEMİZLİK ADAYI', text)
            continue
        usable.append((cue, text))
        # Bu biçimler bağlama göre doğru da olabilir; yalnızca öneri verilir.
        for match in re.finditer(r'\b(bende|sende|bizde|sizde)\b', text, re.I):
            token = match.group()
            candidates = {'bende': 'ben de', 'sende': 'sen de',
                          'bizde': 'biz de', 'sizde': 'siz de'}
            suggestion = candidates[token.lower()]
            if token[0].isupper():
                suggestion = suggestion[0].upper() + suggestion[1:]
            add_row(rows, file, cue, 'BAĞLAM KONTROLÜ - de/da', token, suggestion)
        for match in re.finditer(r'\b(sabahta)\b', text, re.I):
            add_row(rows, file, cue, 'BAĞLAM KONTROLÜ - de/da',
                    match.group(), 'sabah da (bağlama bağlı)')

    if not usable:
        finish()
        return len(cues), rows

    # Tek bir Word belgesi: Word'u her altyazi satirinda yeniden acmayiz.
    notify(f'Word belgesi hazırlanıyor: {len(usable)} altyazı bloğu')
    stage('Word belgesi oluşturma')
    doc = word.Documents.Add()
    try:
        texts = [text for _,text in usable]
        content = doc.Content
        content.Text = '\r'.join(texts)
        content.LanguageID = TURKCE
        content.NoProofing = False
        doc.SpellingChecked = False
        doc.GrammarChecked = False

        # No per-paragraph COM calls; use the exact text sent to Word.
        notify(f'Bloklar Word ile eşleştiriliyor: {len(usable)}/{len(usable)}')
        starts = paragraph_starts(texts)
        metrics['blocks'] = len(usable)
        suggestion_cache = {}

        def cue_for(error):
            ix = bisect.bisect_right(starts, int(error.Start)) - 1
            if ix < 0 or ix >= len(usable):
                return None
            return usable[ix][0]

        stage('Word yazım hesaplama')
        notify('Word yazım hatalarını hesaplıyor; bu aşama biraz sürebilir')
        spelling = doc.SpellingErrors
        spelling_count = spelling.Count
        metrics['spelling_errors'] = spelling_count
        stage('Yazım önerileri')
        notify(f'Yazım önerileri alınıyor: 0/{spelling_count}')
        for i in range(1, spelling_count + 1):
            if i == 1 or i % 10 == 0 or i == spelling_count:
                notify(f'Yazım önerileri alınıyor: {i}/{spelling_count}')
            error = spelling.Item(i)
            cue = cue_for(error)
            if cue is None:
                continue
            phrase = str(error.Text)
            cue_index = cue_indices.get((str(cue['num']),cue['time'],flat_text(cue['text'])))
            reason = spelling_skip_reason(review,cue_index,phrase) if cue_index is not None else ''
            if reason:
                skipped = metrics['skipped_suggestions']
                skipped[reason] = skipped.get(reason,0) + 1
                continue
            key = (flat_text(cue['text']), int(error.Start)-starts[bisect.bisect_right(starts,int(error.Start))-1], phrase)
            if key in suggestion_cache:
                suggestions = suggestion_cache[key]
                metrics['suggestion_cache_hits'] += 1
            else:
                suggestions = []
                try:
                    metrics['suggestion_requests'] += 1
                    collection = error.GetSpellingSuggestions()
                    for n in range(1, min(collection.Count, 5) + 1):
                        suggestions.append(str(collection.Item(n).Name))
                    suggestion_cache[key] = suggestions
                except Exception:
                    # Transient failures are not cached as an empty success.
                    pass
            add_row(rows, file, cue, 'WORD YAZIM', phrase, ' | '.join(suggestions))
        if detailed_grammar:
            stage('Word dilbilgisi hesaplama')

            notify('Word dilbilgisi uyarılarını hesaplıyor; bu aşama biraz sürebilir')
            grammar = doc.GrammaticalErrors
            grammar_count = grammar.Count
            metrics['grammar_errors'] = grammar_count
            stage('Dilbilgisi uyarıları')
            notify(f'Dilbilgisi uyarıları alınıyor: 0/{grammar_count}')
            for i in range(1, grammar_count + 1):
                if i == 1 or i % 10 == 0 or i == grammar_count:
                    notify(f'Dilbilgisi uyarıları alınıyor: {i}/{grammar_count}')
                error = grammar.Item(i)
                cue = cue_for(error)
                if cue is not None:
                    add_row(rows, file, cue, 'WORD DİL BİLGİSİ',
                            str(error.Text).strip())
        else:
            metrics['grammar_errors'] = None
            notify('Ayrıntılı Word dilbilgisi taraması kapalı; yazım ve yerel kontroller tamamlandı')
    finally:
        stage('Word belgesi kapatma')
        try:
            doc.Close(SaveChanges=False)
        finally:
            finish()
    notify('Bu dosyanın Word denetimi tamamlandı')
    return len(cues), rows


def save_timing_report(results):
    RAPOR_KLASORU.mkdir(exist_ok=True)
    path = RAPOR_KLASORU / ('Word_Sure_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.json')
    with path.open('x',encoding='utf-8') as out:
        json.dump(results,out,ensure_ascii=False,indent=2)
    return path


def save_report(rows):
    folder = RAPOR_KLASORU
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    path = folder / f'Word_Denetim_{stamp}.csv'
    with path.open('x', newline='', encoding='utf-8-sig') as out:
        writer = csv.DictWriter(out, fieldnames=OUTPUT_COLUMNS, delimiter=';')
        writer.writeheader()
        writer.writerows(rows)
    return path


def main():
    root = tk.Tk()
    root.withdraw()
    try:
        from WordBaglanti import word_session
        selected = filedialog.askopenfilename(
            title='Word ile denetlenecek Türkçe SRT dosyasını seç',
            filetypes=[('SRT altyazı', '*.srt')])
        if not selected:
            return
        file = Path(selected)
        print('Word açılıyor (arka planda)...', flush=True)
        with word_session() as (word, details):
            total, rows = inspect_file(word, file)
        report = save_report(rows)
        print(f'\nSRT blok sayısı: {total}\nUyarı: {len(rows)}\nRapor: {report}')
        print('Orijinal SRT değiştirilmedi.')
        messagebox.showinfo('Word denetimi bitti',
                            f'Blok: {total}\nUyarı: {len(rows)}\n\nRapor:\n{report}\n\n'
                            'SRT değiştirilmedi.')
    except Exception as exc:
        print('HATA:', exc)
        messagebox.showerror('Word denetim hatası', str(exc))
    finally:
        root.destroy()


if __name__ == '__main__':
    main()
