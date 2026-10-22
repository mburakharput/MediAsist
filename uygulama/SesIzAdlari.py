"""Audio track titles from recorded ISO language tags; unknown tags stay untouched."""
import re

GROUPS = {
    'tr tur':'Türkçe','en eng':'İngilizce','ja jpn':'Japonca','ko kor':'Korece',
    'de deu ger':'Almanca','fr fra fre':'Fransızca','es spa':'İspanyolca',
    'it ita':'İtalyanca','pt por':'Portekizce','ru rus':'Rusça','ar ara':'Arapça',
    'zh zho chi cmn':'Çince','yue':'Kantonca','hi hin':'Hintçe','fa fas per':'Farsça',
    'nl nld dut':'Felemenkçe','sv swe':'İsveççe','no nor nb nob nn nno':'Norveççe',
    'da dan':'Danca','fi fin':'Fince','pl pol':'Lehçe','cs ces cze':'Çekçe',
    'sk slk slo':'Slovakça','hu hun':'Macarca','el ell gre':'Yunanca',
    'ro ron rum':'Rumence','bg bul':'Bulgarca','uk ukr':'Ukraynaca',
    'sr srp':'Sırpça','hr hrv':'Hırvatça','bs bos':'Boşnakça','sl slv':'Slovence',
    'he heb':'İbranice','id ind':'Endonezce','ms msa may':'Malayca',
    'th tha':'Tayca','vi vie':'Vietnamca','ta tam':'Tamilce','te tel':'Teluguca',
    'bn ben':'Bengalce','ur urd':'Urduca','az aze':'Azerbaycan Türkçesi',
    'ka kat geo':'Gürcüce','hy hye arm':'Ermenice','ku kur':'Kürtçe',
    'is isl ice':'İzlandaca','ga gle':'İrlandaca','cy cym wel':'Galce',
    'et est':'Estonca','lv lav':'Letonca','lt lit':'Litvanca','sq sqi alb':'Arnavutça',
    'mk mkd mac':'Makedonca','af afr':'Afrikanca','sw swa':'Svahili',
}
LANGUAGES={code:name for codes,name in GROUPS.items() for code in codes.split()}


def audio_track_name(track):
    if track.get('type')!='audio':return None
    props=track.get('properties',{})
    code=str(props.get('language_ietf') or props.get('language') or '').lower().split('-')[0]
    name=LANGUAGES.get(code)
    if not name:return None
    old=props.get('track_name','')
    if props.get('commentary') or re.search(r'commentary|director.?s? comment|yönetmen yorumu',old,re.I):
        name+=' · Yorum'
    if props.get('visual_impaired') or props.get('text_descriptions') or re.search(r'audio.?description|sesli betim',old,re.I):
        name+=' · Sesli betimleme'
    return name


def audio_name_changes(data,kept=None):
    tracks=kept if kept is not None else data.get('tracks',[])
    return {t['id']:name for t in tracks if (name:=audio_track_name(t)) is not None and name!=t.get('properties',{}).get('track_name','')}
