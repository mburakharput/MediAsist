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
    "Üste al (\\an8)": ("{\\an8}", ""),
    "Alta al (\\an2)": ("{\\an2}", ""),
    "Müzik ♪": ("♪ ", " ♪"),
    "Müzik ♫": ("♫ ", " ♫"),
    "Konuşma çizgisi": ("— ", ""),
    "Köşeli parantez": ("[", "]"),
}
POSITION = re.compile(r"^\{\\an[1-9]\}")
TAGS = re.compile(r"</?(?:i|b|u|font)(?:\s+[^>]*)?>", re.I)

def upper_tr(text):
    return text.replace("i", "İ").replace("ı", "I").upper()

def lower_tr(text):
    return text.replace("I", "ı").replace("İ", "i").lower()

def transform(text, action, start=0, end=None):
    if end is None: end=len(text)
    if not (0 <= start <= end <= len(text)):
        raise ValueError("Metin seçimi geçersiz")
    selected=text[start:end]
    if action == "BÜYÜK HARF": result=upper_tr(selected)
    elif action == "küçük harf": result=lower_tr(selected)
    elif action == "Cümle başı büyük": result=upper_tr(selected[:1])+selected[1:]
    elif action == "Her Kelime Büyük": result=" ".join(upper_tr(w[:1])+w[1:] for w in selected.split(" "))
    elif action == "Büyük/küçük ters": result="".join(lower_tr(c) if c.isupper() else upper_tr(c) for c in selected)
    elif action == "Biçimi kaldır": result=TAGS.sub("",selected)
    elif action == "Konumu kaldır":
        if start!=0: return text
        return POSITION.sub("",text)
    elif action in MARKERS:
        before,after=MARKERS[action]
        # SSA/ASS location prefixes are not meaningful in the middle of a cue.
        if action.startswith(("Üste al","Alta al")):
            return POSITION.sub("",text[:start])+before+text[start:] if start==0 else text
        result=before+selected+after
    else: raise ValueError("Bilinmeyen metin işlemi")
    return text[:start]+result+text[end:]
