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


# A private UID marker preserves duplicate-embedding protection without a visible name.
EMBED_PREFIX=0x4D415354

def embedded_uid(value):
    import hashlib
    return (EMBED_PREFIX<<32)|int.from_bytes(hashlib.sha256(str(value).encode()).digest()[:4],'big')

def is_embedded(track):
    props=track.get('properties',{})
    try:marked=int(props.get('uid',0))>>32==EMBED_PREFIX
    except (ValueError,TypeError):marked=False
    return track.get('type')=='subtitles' and (marked or props.get('track_name')=='MediAsist Türkçe')

def stored_code(track):
    p=track.get('properties',{})
    # A valid tag takes priority; 'und' in IETF must not hide a valid legacy tag.
    for field in ['language_ietf','language']:
        code=str(p.get(field) or '').lower().split('-')[0]
        if code not in ('','und','unknown'):return code
    return 'und'

def inferred_language(track):
    if track.get('type') not in ('audio','subtitles') or stored_code(track)!='und':return None
    name=str(track.get('properties',{}).get('track_name') or '')
    names={'english':'eng','turkish':'tur','japanese':'jpn','korean':'kor','german':'deu','french':'fra','spanish':'spa','italian':'ita','russian':'rus','portuguese':'por','arabic':'ara','chinese':'zho','hindi':'hin'}
    names.update({label:codes.split()[-1] for codes,label in GROUPS.items()})
    names.update({code:code for code in LANGUAGES if len(code)==3})
    def norm(v):return v.casefold().replace('ı','i')
    found={LANGUAGES[code]:code for word,code in names.items() if code in LANGUAGES and re.search(r'(?<!\w)'+re.escape(norm(word))+r'(?!\w)',norm(name))}
    prefixes=[word for word in names if re.match(r'^(?:mediasist\s+)?'+re.escape(norm(word))+r'(?!\w)',norm(name).strip())]
    return next(iter(found.values())) if len(found)==1 and prefixes else None

def track_name_update(track):
    if track.get('type') not in ('audio','subtitles'):return None
    p=track.get('properties',{});code=inferred_language(track) or stored_code(track);label=LANGUAGES.get(code)
    old=str(p.get('track_name') or '')
    if not label:return None
    if old in (label,'MediAsist Türkçe') or (old.casefold() in ('english','turkish','japanese','korean','german','french','spanish','italian','russian','portuguese','arabic','chinese','hindi') and inferred_language(dict(type=track.get('type'),properties=dict(language='und',track_name=old))) in [c for codes,label_name in GROUPS.items() if label_name==label for c in codes.split()]):return ''
    if old.startswith(label+' · '):return old[len(label)+3:]
    return None

def audio_track_name(track):
    return track_name_update(track) if track.get('type')=='audio' else None

def audio_name_changes(data,kept=None):
    tracks=kept if kept is not None else data.get('tracks',[])
    return {t['id']:name for t in tracks if (name:=track_name_update(t)) is not None and name!=t.get('properties',{}).get('track_name','')}

def metadata_changes(data,tracks=None):
    tracks=list(data.get('tracks',[]) if tracks is None else tracks)
    return dict(names=audio_name_changes(data,tracks),languages={t['id']:code for t in tracks if (code:=inferred_language(t))},uids={t['id']:embedded_uid(t.get('properties',{}).get('uid',t['id'])) for t in tracks if t.get('type')=='subtitles' and t.get('properties',{}).get('track_name')=='MediAsist Türkçe'})

def has_metadata_changes(data,tracks=None):return any(metadata_changes(data,tracks).values())
