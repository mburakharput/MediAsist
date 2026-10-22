"""SRT önerileri: konuma bağlı onay, kaynak doğrulama ve çakışmasız kayıt."""
import csv
import hashlib
import json
import re
from itertools import product
from dataclasses import dataclass, field
from pathlib import Path

TIME = re.compile(r'^\d{1,3}:\d{2}:\d{2}[,.]\d{3}\s*-->\s*\d{1,3}:\d{2}:\d{2}[,.]\d{3}(?:\s+.*)?$')
CREDIT = re.compile(r'^(?:(?:çeviri|çeviren|tercüme|senkron|senkronizasyon|altyazı hazırlayan|translated by|subtitles? by|sync by|resync by)|çeviri\s*(?:ve|&|/)\s*senkron)\s*[:：-]\s*[\w .@-]{2,70}$', re.I)
AD = re.compile(r'^(?:https?://|www\.)\S+\s*[-–:]?\s*(?:ücretsiz izle|film izle|dizi izle|altyazı indir|hemen üye ol|reklam)\s*[.!]*$', re.I)
POOL = json.loads((Path(__file__).resolve().parent / 'Sozluk' / 'tdk_dogrulanmis_sapka.json').read_text(encoding='utf-8'))
ACCENT_POOL = {row['ifade']: row for row in POOL['kayitlar']}
TDK_ACCENT_WORDS = {word for row in POOL['kayitlar'] for value in row['oneriler']
                    for word in re.findall(r'[^\W\d_]+', value) if 'â' in word}
PHRASE_POOL = [(re.compile(r'(?<!\w)' + r'\s+'.join(re.escape(part) for part in plain.split()) + r'(?!\w)', re.I), row)
               for plain, row in ACCENT_POOL.items() if ' ' in plain]
LEGACY_ACCENTS = {'klasik', 'mesela', 'evlat', 'felaket', 'ilan', 'reklam'}

def lower_tr(text):
    return text.replace('I', 'ı').replace('İ', 'i').lower()

_WORDS = json.loads((Path(__file__).resolve().parent / 'Sozluk' / 'tdk_sozcuk_dizini.json').read_text(encoding='utf-8'))['maddeler']
COMMON_WORDS = {lower_tr(word) for word in _WORDS if word and word[0].islower() and re.fullmatch(r'[^\W\d_]+', word)}
PROPER_WORDS = {lower_tr(word) for word in _WORDS if word and word[0].isupper() and re.fullmatch(r'[^\W\d_]+', word)}
COMMON_WORDS.update(key for key, row in ACCENT_POOL.items() if row['otomatik'])
COMMON_WORDS.update({'bende', 'sende', 'bizde', 'sizde', 'sabahta'})
IGNORED_WORDS = {'ama', 'ee', 'aa', 'eh', 'vah'}

# Nominal inflection candidates, never automatic. The headword remains TDK-based;
# these generated inflections are not presented as separately verified TDK entries.
NO_INFLECTION = {'hâlâ', 'pekâlâ', 'âlâ', 'alâ', 'hattâ', 'illâ', 'bilâ', 'lâ', 'velhâsıl', 'hâlbuki', 'hâlbuki'}

def inflected_accents():
    result = {}
    def add(value):
        plain = value.replace('â','a')
        if plain != value:
            result.setdefault(plain,set()).add(value)
    for row in ACCENT_POOL.values():
        if ' ' in row['ifade']:
            continue
        for stem in row['oneriler']:
            if stem in NO_INFLECTION or not re.fullmatch(r'[^\W\d_]+',stem):
                continue
            vowels = [v for v in stem if v in 'aeıioöuüâ']
            if not vowels:
                continue
            last = vowels[-1]
            front = last in 'eiöü' or bool(re.search('âl$',stem))
            a = 'e' if front else 'a'
            high = ('ü' if front else 'u') if last in 'oöuü' else ('i' if front else 'ı')
            plural = 'l'+a+'r'
            # Plural is followed by unrounded high vowels.
            bases = [(stem,high),(stem+plural,'i' if front else 'ı')]
            for base,h in bases:
                vowel_end = base[-1] in 'aeıioöuüâ'
                d = 't' if base[-1] in 'fstkçşhp' else 'd'
                add(base)
                for suffix in ((('y'+h,'y'+a,'n'+h+'n',d+a,d+a+'n','yl'+a)) if vowel_end else (h,a,h+'n',d+a,d+a+'n','l'+a)):
                    target_base = base
                    if base == 'kâğıt' and suffix[0] in 'aeıioöuü':
                        target_base = 'kâğıd'
                    add(target_base+suffix)
                possessions = (('m','n','s'+h,'m'+h+'z','n'+h+'z') if vowel_end else (h+'m',h+'n',h,h+'m'+h+'z',h+'n'+h+'z'))
                for suffix in possessions:
                    target_base = 'kâğıd' if base == 'kâğıt' else base
                    possessed = target_base+suffix
                    add(possessed)
                    # First/second person possessed forms have regular case suffixes.
                    if suffix not in (h,'s'+h):
                        for case in (h,a,d+a,d+a+'n',h+'n','l'+a):
                            add(possessed+case)
                    else:
                        for case in ('n'+h,'n'+a,'nd'+a,'nd'+a+'n','n'+h+'n','yl'+a):
                            add(possessed+case)
    return result

POOL_CANONICAL_WORDS = {lower_tr(word) for row in ACCENT_POOL.values() for value in row['oneriler'] for word in re.findall(r'[^\W\d_]+',value)}
INFLECTED_ACCENTS = inflected_accents()
INFLECTED_ACCENT_WORDS = {word for values in INFLECTED_ACCENTS.values() for word in values}

def il_suspect(token):
    return (len(token) > 1 and 'I' in token[1:] and any(c.islower() for c in token)
            and lower_tr(token) not in COMMON_WORDS)

def il_correction(token, vocabulary=COMMON_WORDS):
    # Büyük harfle başlayan adları ve kısaltmaları ihtiyatlı biçimde koru.
    if not il_suspect(token) or not token[0].islower():
        return None
    positions = [i for i, char in enumerate(token) if char == 'I']
    if len(positions) > 6:
        return None
    candidates = set()
    for letters in product(('I', 'l'), repeat=len(positions)):
        chars = list(token)
        for position, letter in zip(positions, letters):
            chars[position] = letter
        candidate = ''.join(chars)
        if candidate != token and 'I' not in candidate and candidate in vocabulary and ('â' not in candidate or candidate in TDK_ACCENT_WORDS):
            candidates.add(candidate)
    return next(iter(candidates)) if len(candidates) == 1 else None

def word_spans(text):
    excluded = [m.span() for m in re.finditer(r'<[^>]*>|\{\\[^}]*\}', text)]
    return [m for m in re.finditer(r'\b[^\W\d_]+\b', text)
            if not any(a <= m.start() < b for a, b in excluded)]

def phrase_correction(original, target):
    """Boşluk, satır sonu ve harf büyüklüğünü koruyarak yalnız â ekle."""
    source_words, target_words = word_spans(original), word_spans(target)
    if len(source_words) != len(target_words):
        return None
    result = original
    for src, dst in reversed(list(zip(source_words, target_words))):
        if lower_tr(src.group()).replace('â', 'a') != lower_tr(dst.group()).replace('â', 'a'):
            return None
        text = ''.join(('Â' if a.isupper() else 'â') if b == 'â' else a
                       for a, b in zip(src.group(), lower_tr(dst.group())))
        result = result[:src.start()] + text + result[src.end():]
    return result

def upper_tr(text):
    return text.replace('i', 'İ').replace('ı', 'I').upper()

def ends_sentence(text):
    text = flat(text).rstrip()
    # Alıntı bitişi dış cümlenin bitişi olmayabilir: '"... var." var'.
    if text.endswith(('"', '”', '’', "'", '»', ')', ']')):
        return False
    if text.endswith(('...', '…')):
        return False
    if text.endswith(('!', '?')):
        return True
    if text.endswith('.'):
        word = re.search(r'([^\s.]+)\.$', text)
        return bool(word and not word[1].isdigit() and len(word[1]) > 1 and word[1].lower() not in
                    {'dr', 'prof', 'doç', 'sn', 'bay', 'bayan', 'vb', 'vs', 'bkz', 'no', 'st', 'mr', 'mrs', 'ms'})
    return False

def sentence_start(cues, index, position):
    prefix = flat(cues[index].text[:position])
    # Satır sonu tek başına yeni cümle değildir. Konuşmacı çizgisi de yeterli kanıt sayılmaz.
    if re.search(r'\w', prefix):
        return ends_sentence(prefix)
    if prefix.strip(' -–—\"“”‘’\'«»('):
        return False
    if index == 0:
        return True
    previous = index - 1
    while previous >= 0 and cleanup(cues[previous].text):
        previous -= 1
    return previous < 0 or ends_sentence(cues[previous].text)

def flat(text):
    return ' '.join(re.sub(r'\{\\[^}]*\}|<[^>]*>', '', text).split())

def cleanup(text):
    # Yalnızca bütünü imza/reklam olan bloklar. Diyaloğa gömülü ifadeler korunur.
    visible = re.sub(r'\{\\[^}]*\}|<[^>]*>', '', text).strip()
    if '\n' in visible or len(visible) > 160:
        return False
    return bool(CREDIT.fullmatch(visible) or AD.fullmatch(visible))

@dataclass
class Cue:
    number: str
    time: str
    text: str
    start: int
    end: int

@dataclass
class Proposal:
    cue: int
    category: str
    phrase: str
    choices: list
    start: int = -1
    end: int = -1
    decision: str = 'Beklet'
    replacement: str = ''
    note: str = ''

@dataclass
class Review:
    path: Path
    raw: bytes
    content: str
    encoding: str
    cues: list
    proposals: list = field(default_factory=list)
    protected_names: set = field(default_factory=set)

    @classmethod
    def load(cls, path):
        path = Path(path).resolve()
        raw = path.read_bytes()
        from SrtBicimi import decode
        content,encoding=decode(raw)
        cues = []
        seen = set()
        for chunk in re.finditer(r'[^\r\n]+(?:\r?\n(?!\r?\n)[^\r\n]+)*', content):
            lines = chunk.group().splitlines(keepends=True)
            if len(lines) < 2 or not lines[0].strip().isdigit() or not TIME.fullmatch(lines[1].strip()):
                raise ValueError('Geçersiz SRT bloğu; numara ve zaman satırı gerekli')
            number = lines[0].strip()
            if number in seen:
                raise ValueError('Tekrarlanan SRT blok numarası: ' + number)
            seen.add(number)
            start = chunk.start() + len(lines[0]) + len(lines[1])
            cues.append(Cue(number, lines[1].rstrip('\r\n'), content[start:chunk.end()], start, chunk.end()))
        if not cues:
            raise ValueError('SRT bloğu bulunamadı')
        review = cls(path, raw, content, encoding, cues)
        review.protected_names.update(PROPER_WORDS - COMMON_WORDS)
        review.protected_names.update(lower_tr(m.group()) for m in word_spans(path.stem)
                                      if len(m.group()) > 1)
        for i, cue in enumerate(cues):
            for m in word_spans(cue.text):
                token = m.group()
                if lower_tr(token) == 'pekala':
                    continue
                if token.isupper() and lower_tr(token) in COMMON_WORDS:
                    continue
                if token[0].isupper() and (lower_tr(token) not in COMMON_WORDS or
                        not sentence_start(cues, i, m.start())):
                    review.protected_names.add(lower_tr(token))
        for i, cue in enumerate(cues):
            if cleanup(cue.text):
                review.proposals.append(Proposal(i, 'Otomatik imza/reklam temizliği', cue.text, [''],
                                                0, len(cue.text), 'Otomatik', ''))
                continue
            phrase_candidates = []
            for pattern, row in PHRASE_POOL:
                for match in pattern.finditer(cue.text):
                    if review.name_span(i, match.start(), match.end()):
                        continue
                    choices = [value for target in row['oneriler']
                               if (value := phrase_correction(match.group(), target)) is not None and value != match.group()]
                    if choices:
                        phrase_candidates.append((match.start(), match.end(), match.group(), row, choices))
            covered = []
            # En uzun sözlük ifadesi önceliklidir; aynı alan için ikinci işlem üretme.
            for start, end, phrase, row, choices in sorted(phrase_candidates, key=lambda item: (-(item[1]-item[0]), item[0])):
                if any(max(start, a) < min(end, b) for a, b in covered):
                    continue
                covered.append((start, end))
                auto = row['otomatik'] and len(choices) == 1
                review.proposals.append(Proposal(i, 'Otomatik TDK ifade düzeltmesi' if auto else 'TDK ifade — bağlam kontrolü',
                    phrase, choices, start, end, 'Otomatik' if auto else 'Beklet', choices[0] if auto else '',
                    note='TDK madde listesinde çok sözcüklü ifade; satır sonları korunur.'))
            # Konumları ham SRT üzerinde bul; biçimlendirme etiketlerinin içini atla.
            excluded = [m.span() for m in re.finditer(r'<[^>]*>|\{\\[^}]*\}', cue.text)]
            for match in re.finditer(r'\b[^\W\d_]+\b', cue.text):
                if any(a <= match.start() < b for a, b in excluded):
                    continue
                token = match.group()
                if any(a <= match.start() < b for a, b in covered):
                    continue
                corrected = il_correction(token)
                if il_suspect(token):
                    # Bu tür OCR uyarıları hiçbir durumda onay sırasına girmez.
                    if corrected and lower_tr(token) not in review.protected_names and corrected not in review.protected_names and not cue.text[match.end():].startswith(("'", '’')):
                        if sentence_start(cues, i, match.start()):
                            corrected = upper_tr(corrected[0]) + corrected[1:]
                        review.proposals.append(Proposal(i, 'Otomatik I/l karakter düzeltmesi', token,
                            [corrected], match.start(), match.end(), decision='Otomatik', replacement=corrected,
                            note='Özgün biçim sözlükte yok; küçük l ile oluşan tek sözlük karşılığı kullanıldı.'))
                    continue
                if review.name_span(i, match.start(), match.end()):
                    continue
                normalized = lower_tr(token)
                plain = normalized.replace('â', 'a')
                if 'â' in normalized and normalized not in INFLECTED_ACCENT_WORDS and normalized not in TDK_ACCENT_WORDS and plain in COMMON_WORDS and plain not in ACCENT_POOL:
                    corrected = token.replace('â', 'a').replace('Â', 'A')
                    if sentence_start(cues, i, match.start()) and corrected[0].islower():
                        corrected = upper_tr(corrected[0]) + corrected[1:]
                    review.proposals.append(Proposal(i, 'Otomatik TDK şapkasız yazım', token, [corrected],
                        match.start(), match.end(), 'Otomatik', corrected,
                        note='Şapkalı biçim TDK listesinde yok; şapkasız madde listede bulundu.'))
                    continue
                pool_row = ACCENT_POOL.get(plain) if plain not in LEGACY_ACCENTS else None
                inflected = not pool_row and normalized not in INFLECTED_ACCENT_WORDS and normalized not in COMMON_WORDS and normalized not in POOL_CANONICAL_WORDS
                inflected_choices = sorted(INFLECTED_ACCENTS.get(plain, set()) - {normalized}) if inflected else []
                if inflected_choices:
                    pool_row = {'oneriler':inflected_choices, 'otomatik':False}
                candidates = [c for c in pool_row['oneriler'] if c != normalized] if pool_row else []
                # Doğru yazılmış şapkalı sözcükleri ve farklı bir şapka yerleşimi gerektirenleri koru.
                if pool_row and normalized in pool_row['oneriler']:
                    candidates = []
                beginning = sentence_start(cues, i, match.start())
                if not candidates:
                    if beginning and token[0].islower():
                        review.proposals.append(Proposal(i, 'Otomatik cümle başı büyük harf', token,
                            [upper_tr(token[0]) + token[1:]], match.start(), match.end(),
                            decision='Otomatik', replacement=upper_tr(token[0]) + token[1:],
                            note='Önceki cümlenin bitişi kontrol edildi; satır/blok değişimi tek başına yeterli sayılmaz.'))
                    continue
                choices = []
                for candidate in candidates:
                    if token.isupper():
                        candidate = upper_tr(candidate)
                    elif token[0].isupper() or beginning:
                        candidate = upper_tr(candidate[0]) + candidate[1:]
                    choices.append(candidate)
                suggestion = choices[0]
                # Büyük harfli tek sözcüklük başlıklar ve apostroflu adlar onay bekler.
                title_or_name = (len(re.findall(r'\b[^\W\d_]+\b', flat(cue.text))) == 1
                                 or cue.text[match.end():].startswith(("'", '’')))
                automatic = pool_row['otomatik'] and len(choices) == 1 and (token.islower() or
                    (beginning and token.istitle() and not title_or_name) or
                    (normalized == 'pekala' and token.istitle()))
                review.proposals.append(Proposal(i,
                    'Otomatik şapkalı harf düzeltmesi' if automatic else ('Ekli şapkalı sözcük — bağlam kontrolü' if inflected_choices else 'Şapkalı harf — bağlam kontrolü'),
                    token, choices, match.start(), match.end(),
                    decision='Otomatik' if automatic else 'Beklet',
                    replacement=suggestion if automatic else '',
                    note='Anlam ayrımı gerektirmeyen sözlük düzeltmesi; cümle başlangıcı ve önceki blok kontrol edildi.'
                    if automatic else ('TDK kökünden çekim ekiyle üretilmiş aday; ekli biçim ayrı bir TDK maddesi olarak doğrulanmadı. Anlamı kontrol edip kabul edin.' if inflected_choices else 'Anlamı ve özel isim/film adı olup olmadığını kontrol edin. Yalnızca kabul ederseniz uygulanır.')))
        return review

    def add_rows(self, rows):
        by_number = {cue.number: i for i, cue in enumerate(self.cues)}
        for row in rows:
            # Aynı adlı farklı dosyalara rapor uygulanmaz.
            if Path(row['dosya']).resolve() != self.path:
                continue
            i = by_number.get(str(row['blok']))
            if i is None:
                continue
            cue = self.cues[i]
            if cleanup(cue.text):
                continue
            phrase = row['ifade'].strip()
            choices = [re.sub(r'\s*\(bağlama bağlı\)\s*$', '', s).strip()
                       for s in row['oneriler'].split(' | ') if s.strip()]
            note = 'Kullanıcı onayı gerekli; özel isim/film adı olabilir.'
            positions = list(re.finditer(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', cue.text)) if phrase else []
            valid = row['zaman'].strip() == cue.time.strip() and flat(row['altyazi']) == flat(cue.text)
            start, end = (-1, -1)
            if valid and len(positions) == 1:
                start, end = positions[0].span()
            else:
                note = 'Rapor/metin eşleşmesi belirsiz veya ifade tekrarlı; kabul devre dışı.'
            # A dedicated accent candidate owns this exact span. Do not offer a
            # competing lexical Word substitution such as dahimiz -> dahlimiz.
            if row['kategori'] == 'WORD YAZIM' and start >= 0 and any(
                    p.cue == i and p.start == start and p.end == end
                    and p.category == 'Ekli şapkalı sözcük — bağlam kontrolü' for p in self.proposals):
                continue
            key = (i, row['kategori'], phrase, tuple(choices))
            if any((p.cue, p.category, p.phrase, tuple(p.choices)) == key for p in self.proposals):
                continue
            self.proposals.append(Proposal(i, row['kategori'], phrase, choices, start, end, note=note))

    def name_span(self, cue_index, start, end):
        text = self.cues[cue_index].text
        words = word_spans(text)
        for m in words:
            if m.start() >= end or m.end() <= start:
                continue
            token = m.group()
            if il_suspect(token):
                return True
            if lower_tr(token) in IGNORED_WORDS:
                return True
            if lower_tr(token) in self.protected_names:
                return True
            if text[m.end():].startswith(("'", '’')):
                return True
            if lower_tr(token) == 'pekala' and not token.isupper():
                continue
            if token[0].isupper() and (token.isupper() or (len(words) == 1 and not ends_sentence(text)) or
                    lower_tr(token) not in COMMON_WORDS or not sentence_start(self.cues, cue_index, m.start())):
                return True
        return False

    def requires_review(self, proposal):
        # Rapor uyarısı ile uygulanabilir öneriyi ayır: onay listesinde yalnız
        # kaynakta konumu belli ve gerçek bir düzeltme sunan kayıtlar bulunur.
        if proposal.decision == 'Otomatik' or proposal.start < 0:
            return False
        original = self.cues[proposal.cue].text[proposal.start:proposal.end]
        return any(choice.strip() and choice != original and
                   not self.acceptance_problem(proposal, choice)
                   for choice in proposal.choices)

    def acceptance_problem(self, proposal, replacement):
        if proposal.decision == 'Otomatik':
            return 'Bu düzeltme yeni çıktıya otomatik uygulanacak; onay gerekmiyor.'
        if proposal.start < 0:
            return 'İfade kaynakta kesin eşleştirilemedi; kabul edilemez. Reddet veya Beklet ile ilerleyin.'
        if self.name_span(proposal.cue, proposal.start, proposal.end):
            return 'Özel isim veya başlık olabilecek ifade korunuyor; değiştirilmez.'
        if not replacement.strip():
            return 'Word bu kayıt için düzeltme metni vermemiş. Alana kendi düzeltmenizi yazın veya Reddet/Beklet ile ilerleyin.'
        allowed_inflection = (proposal.category == 'Ekli şapkalı sözcük — bağlam kontrolü'
                              and replacement in proposal.choices
                              and lower_tr(replacement) in INFLECTED_ACCENTS.get(lower_tr(proposal.phrase),set()))
        if not allowed_inflection and any('â' in lower_tr(m.group()) and lower_tr(m.group()) not in TDK_ACCENT_WORDS
               for m in word_spans(replacement)):
            return 'Önerilen şapkalı yazım resmî TDK kaynaklarından doğrulanmadığı için uygulanmaz.'
        if any('â' in lower_tr(m.group()) and lower_tr(m.group()).replace('â', 'a') in LEGACY_ACCENTS
               for m in word_spans(replacement)):
            return 'Bu eski şapkalı yazım yeni düzeltme olarak uygulanmaz.'
        original = self.cues[proposal.cue].text[proposal.start:proposal.end]
        if '-->' in replacement or re.findall(r'\r\n|\r|\n', replacement) != re.findall(r'\r\n|\r|\n', original):
            return 'Düzeltme özgün satır sonlarını korumalı; zaman satırı içeremez.'
        for other in self.proposals:
            if other is not proposal and other.cue == proposal.cue and other.decision in ('Kabul', 'Otomatik') and max(other.start, proposal.start) < min(other.end, proposal.end):
                return 'Bu ifadede uygulanacak başka düzeltme var. Çakışan öneri kabul edilemez; Reddet/Beklet ile ilerleyin.'
        return ''

    def decide(self, proposal, decision, replacement=''):
        if proposal.decision == 'Otomatik':
            raise ValueError('Otomatik işlem kararı değiştirilemez')
        if decision not in ('Kabul', 'Reddet', 'Beklet'):
            raise ValueError('Geçersiz karar')
        if decision == 'Kabul':
            problem = self.acceptance_problem(proposal, replacement)
            if problem:
                raise ValueError(problem)
        proposal.decision, proposal.replacement = decision, replacement

    def cue_text(self, index):
        result = self.cues[index].text
        edits = [p for p in self.proposals if p.cue == index and p.decision in ('Kabul', 'Otomatik')]
        for p in sorted(edits, key=lambda p: p.start, reverse=True):
            result = result[:p.start] + p.replacement + result[p.end:]
        return result

    def save(self, folder=None):
        if self.path.read_bytes() != self.raw:
            raise ValueError('Kaynak SRT değişti; yeniden denetleyin')
        result = self.content
        for i in reversed(range(len(self.cues))):
            cue = self.cues[i]
            result = result[:cue.start] + self.cue_text(i) + result[cue.end:]
        # İmza/reklam bloklarında metin boş kalır; bütün numara/zaman satırları aynen korunur.
        from SrtBicimi import remove_empty_blocks
        result=remove_empty_blocks(result)
        payload = result.encode(self.encoding)
        report_data = {'kaynak': str(self.path), 'sha256': hashlib.sha256(self.raw).hexdigest(),
                       'not': 'Temizlenen blokların numara ve zaman satırları korunur, metin boşaltılır.',
                       'kararlar': [dict(blok=self.cues[p.cue].number, zaman=self.cues[p.cue].time,
                                        kategori=p.category, ifade=p.phrase, karar=p.decision,
                                        yeni=p.replacement, oneriler=p.choices, onizlemede=self.requires_review(p), orijinal_cumle=self.cues[p.cue].text,
                                        sonuc_cumle=self.cue_text(p.cue), notlar=p.note) for p in self.proposals]}
        version = 1
        while True:
            target = (Path(folder) if folder is not None else self.path.parent) / f'{self.path.stem}.onayli.v{version}.srt'
            report = target.with_suffix('.degisiklik.json')
            try:
                handle = target.open('xb')
            except FileExistsError:
                version += 1
                continue
            try:
                report_created = False
                with handle:
                    with report.open('x', encoding='utf-8') as out:
                        report_created = True
                        json.dump(report_data, out, ensure_ascii=False, indent=2)
                    handle.write(payload)
            except FileExistsError:
                target.unlink()
                version += 1
                continue
            except Exception:
                target.unlink(missing_ok=True)
                if report_created:
                    report.unlink(missing_ok=True)
                raise
            return target, report

def load_csv(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle, delimiter=';')
        required = {'dosya', 'blok', 'zaman', 'kategori', 'ifade', 'oneriler', 'altyazi'}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError('Word raporu sütunları geçersiz')
        return list(reader)
