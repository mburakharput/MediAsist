"""SRT metninde seçili bölüm veya tüm satır için biçim işlemleri."""
import re

MARKERS = {
    "İtalik": ("<i>", "</i>"),
    "Kalın": ("<b>", "</b>"),
    "Altı çizili": ("<u>", "</u>"),
    "Kalın + italik": ("<b><i>", "</i></b>"),
    "Sarı": ('<font color="#ffff00">', "</font>"),
    "Kalın + italik + sarı": ('<i><b><font color="#ffff00">', "</font></b></i>"),
    "Kırmızı": ('<font color="#ff0000">', "</font>"),
    "Yeşil": ('<font color="#00ff00">', "</font>"),
    "Mavi": ('<font color="#0000ff">', "</font>"),
    "Nota ♪": ("♪ ", " ♪"),
    "Çift nota ♫": ("♫ ", " ♫"),
    "Konuşma çizgisi": ("— ", ""),
    "Köşeli parantez": ("[", "]"),
}
COLOR_VALUES={"Sarı":"#ffff00","Kırmızı":"#ff0000","Yeşil":"#00ff00","Mavi":"#0000ff"}

SYMBOLS = {
    "Üç nokta …": "…", "Ve &": "&",
    "Madde işareti •": "•", "Sağ ok →": "→", "Sol ok ←": "←",
    "Yukarı ok ↑": "↑", "Aşağı ok ↓": "↓", "Onay ✓": "✓", "Çarpı ✗": "✗",
    "Yıldız ★": "★", "Kalp ♥": "♥", "Derece °": "°", "Artı eksi ±": "±",
    "Çarpma ×": "×", "Bölme ÷": "÷", "Yaklaşık ≈": "≈", "Sonsuzluk ∞": "∞",
    "Küçük eşit ≤": "≤", "Büyük eşit ≥": "≥", "Pi π": "π",
    "Telif ©": "©", "Tescilli marka ®": "®", "Ticari marka ™": "™",
    "Avro €": "€", "Türk lirası ₺": "₺", "Açılış tırnağı “": "“", "Kapanış tırnağı ”": "”",
}
POSITION_ACTIONS = {
    "Üste al": 8, "Alta al": 2, "Üst sola al": 7, "Üst sağa al": 9,
    "Ortaya al": 5, "Orta sola al": 4, "Orta sağa al": 6,
    "Alt sola al": 1, "Alt sağa al": 3,
}
POSITION = re.compile(r"\{\\an[1-9]\}")
ACTION_GROUPS = {
    "Yazı biçimi": ("İtalik", "Kalın", "Altı çizili", "Kalın + italik", "Biçimi kaldır"),
    "Renkler": ("Sarı", "Kırmızı", "Yeşil", "Mavi"),
    "Ekran konumu": (*POSITION_ACTIONS, "Konumu kaldır"),
    "İşaretler": ("Nota ♪", "Çift nota ♫", "Konuşma çizgisi", "Köşeli parantez", "Üç nokta …", "Yıldız ★", "Ve &"),
    "Simgeler": tuple(action for action in SYMBOLS if action not in ("Üç nokta …","Yıldız ★","Ve &")),
    "Harf düzeni": ("BÜYÜK HARF", "küçük harf", "Cümle başı büyük", "Her Kelime Büyük", "Büyük/küçük ters"),
    "Satır düzeni": ("Satırları birleştir",),
}
ACTIONS = [action for actions in ACTION_GROUPS.values() for action in actions]


def position_action(action):
    # Also accept labels from older clients; UI labels never expose syntax.
    action={"Müzik ♪":"Nota ♪","Müzik ♫":"Çift nota ♫"}.get(action,action)
    normalized = action.replace(chr(92) * 2, chr(92))
    for label, number in POSITION_ACTIONS.items():
        if normalized in (label, label + " (" + chr(92) + "an" + str(number) + ")"):
            return label
    return action


def is_position_action(action):
    return position_action(action) in POSITION_ACTIONS or action == "Konumu kaldır"

TAGS = re.compile(r"</?(?:i|b|u|font)(?:\s+[^>]*)?>", re.I)

def upper_tr(text):
    return text.replace("i", "İ").replace("ı", "I").upper()

def lower_tr(text):
    return text.replace("I", "ı").replace("İ", "i").lower()

def transform(text, action, start=0, end=None):
    if end is None: end=start if action in SYMBOLS else len(text)
    if not (0 <= start <= end <= len(text)):
        raise ValueError("Metin seçimi geçersiz")
    action = position_action(action)
    if action in POSITION_ACTIONS:
        return "{" + chr(92) + "an" + str(POSITION_ACTIONS[action]) + "}" + POSITION.sub("", text)
    if action == "Konumu kaldır":
        return POSITION.sub("", text)
    if action in SYMBOLS:return text[:start]+SYMBOLS[action]+text[end:]
    selected=text[start:end]
    if action == "BÜYÜK HARF": result=upper_tr(selected)
    elif action == "küçük harf": result=lower_tr(selected)
    elif action == "Cümle başı büyük": result=upper_tr(selected[:1])+selected[1:]
    elif action == "Her Kelime Büyük": result=" ".join(upper_tr(w[:1])+w[1:] for w in selected.split(" "))
    elif action == "Büyük/küçük ters": result="".join(lower_tr(c) if c.isupper() else upper_tr(c) for c in selected)
    elif action == "Satırları birleştir": result=" ".join(selected.splitlines())
    elif action == "Biçimi kaldır": result=TAGS.sub("",selected)
    elif action in MARKERS:
        before,after=MARKERS[action]
        result=before+selected+after
    else: raise ValueError("Bilinmeyen metin işlemi")
    return text[:start]+result+text[end:]



def format_color(text,color,start=0,end=None,bold=False,italic=False):
    if not isinstance(color,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',color):raise ValueError('Renk #RRGGBB biçiminde olmalı.')
    if end is None:end=len(text)
    if not 0<=start<=end<=len(text):raise ValueError('Metin seçimi geçersiz')
    before=('<i>' if italic else '')+('<b>' if bold else '')+'<font color="'+color.lower()+'">'
    after='</font>'+('</b>' if bold else '')+('</i>' if italic else '')
    return text[:start]+before+text[start:end]+after+text[end:]


def cursor_offset(text,position):
    return len(text.encode('utf-16-le')[:position*2].decode('utf-16-le'))
