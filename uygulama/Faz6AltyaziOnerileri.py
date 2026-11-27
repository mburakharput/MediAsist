"""Faz 6: explicit local text proposals and read-only third-party subtitle reports.

No model is bundled, no remote endpoint is accepted, and import never writes files.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

SCHEMA = 'mediasist.subtitle-suggestions.v1'
MAX_REPORT_BYTES = 4 * 1024 * 1024
MAX_CUES = 10000
MAX_TEXT = 5000
_TAG = re.compile(r'</?(?:i|b|u|font)(?:\s+[^<>]*)?>', re.I)


@dataclass(frozen=True)
class LocalEndpoint:
    url: str
    model: str

    def __post_init__(self):
        u = urllib.parse.urlsplit(self.url)
        try:
            ip = ipaddress.ip_address(u.hostname or '')
        except ValueError:
            raise ValueError('Yerel API için sayısal localhost IP adresi kullanın (127.0.0.1 veya ::1).') from None
        if (u.scheme != 'http' or str(ip) not in ('127.0.0.1', '::1') or u.username or u.password
                or u.query or u.fragment or u.path.rstrip('/') not in ('/api/chat', '/v1/chat/completions')
                or u.port is None or not (1 <= u.port <= 65535)):
            raise ValueError('Yalnızca açıkça belirtilen localhost HTTP sohbet API uç noktası desteklenir.')
        if not self.model or len(self.model) > 120 or any(ord(c) < 32 for c in self.model):
            raise ValueError('Geçerli bir yerel model adı girin.')


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('Yerel API yönlendirmesi engellendi.')


def validate_proposal(original: str, proposed: str) -> str:
    if not isinstance(proposed, str) or not proposed.strip() or len(proposed) > MAX_TEXT:
        raise ValueError('Öneri boş veya çok uzun.')
    if len(original.splitlines()) != len(proposed.strip().splitlines()):
        raise ValueError('Öneri kaynak altyazının satır düzenini değiştirdi.')
    def structure(value):
        tokens=[]; stack=[]
        for match in _TAG.finditer(value):
            token=match.group(0)
            name=re.match(r'</?([a-z]+)',token,re.I).group(1).lower()
            if token.startswith('</'):
                if not stack or stack[-1]!=name:
                    raise ValueError('Öneride altyazı biçimlendirme etiketlerinin sırası bozuk.')
                stack.pop()
            else:
                stack.append(name)
            tokens.append(token.casefold())
        if stack:
            raise ValueError('Öneride altyazı biçimlendirme etiketi kapanmıyor.')
        return tuple(tokens)
    if structure(original) != structure(proposed):
        raise ValueError('Öneri altyazı biçimlendirme yapısını değiştirdi.')
    return proposed.strip()


def propose_local(endpoint: LocalEndpoint, text: str, context_before='', context_after='', request=None):
    """Only invoked by a user-triggered background task. Never silently sends text."""
    if not text.strip() or len(text) > MAX_TEXT:
        raise ValueError('Seçili metin 1–5000 karakter olmalı.')
    context_before, context_after = (str(v)[:300] for v in (context_before, context_after))
    prompt = ('Translate only SELECTED subtitle text to Turkish. Preserve line count, formatting tags, '
              'proper names, and punctuation. Context is read-only; never translate context. '
              'Return only the translation.\nBEFORE: '+context_before+'\nSELECTED:\n'+text+'\nAFTER: '+context_after)
    messages = [{'role': 'user', 'content': prompt}]
    if urllib.parse.urlsplit(endpoint.url).path.startswith('/api/chat'):
        payload = {'model': endpoint.model, 'messages': messages, 'stream': False}
    else:
        payload = {'model': endpoint.model, 'messages': messages, 'stream': False, 'temperature': 0.1}
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    if request is None:
        opener = urllib.request.build_opener(_NoRedirect())
        request = opener.open
    try:
        req = urllib.request.Request(endpoint.url, data=body, headers={'Content-Type': 'application/json'}, method='POST')
        with request(req, timeout=25) as response:
            if response.headers.get('Content-Length') and int(response.headers['Content-Length']) > 131072:
                raise ValueError('Yerel sunucunun yanıtı çok büyük.')
            data = response.read(131073)
        if len(data) > 131072:
            raise ValueError('Yerel sunucunun yanıtı çok büyük.')
        result = json.loads(data)
        if urllib.parse.urlsplit(endpoint.url).path.startswith('/api/chat'):
            value = result['message']['content']
        else:
            value = result['choices'][0]['message']['content']
        return validate_proposal(text, value)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ValueError('Yerel çeviri sunucusuna bağlanılamadı.') from None
    except (KeyError, TypeError, IndexError, UnicodeError, json.JSONDecodeError):
        raise ValueError('Yerel sunucunun yanıt biçimi geçersiz.') from None


def _parse_vtt(text: str):
    from AltyaziMotoru import millis
    if not text.lstrip('\ufeff').startswith('WEBVTT'):
        raise ValueError('WebVTT başlığı bulunamadı.')
    cues = []
    sections = re.split(r'\n\s*\n', text.replace('\r\n', '\n').replace('\r', '\n').lstrip('\ufeff'))
    for block in sections[1:]:
        lines = block.strip().splitlines()
        if not lines or lines[0].startswith(('NOTE', 'STYLE', 'REGION')):
            continue
        time_idx = next((i for i, line in enumerate(lines[:2]) if '-->' in line), -1)
        if time_idx < 0:
            continue
        start, end = (v.strip() for v in lines[time_idx].split('-->', 1))
        def parse(value):
            value = value.split()[0].replace('.', ',')
            if re.fullmatch(r'\d{2}:\d{2},\d{3}', value):
                value = '00:' + value
            return millis(value)
        a, b = parse(start), parse(end)
        body = '\n'.join(lines[time_idx+1:]).strip()
        if body and b > a:
            cues.append({'start_ms': a, 'end_ms': b, 'source_text': body, 'suggested_text': '', 'status': 'inceleme'})
    return cues


def _str(value, limit=MAX_TEXT):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError('Rapor metin alanı geçersiz.')
    return value


def read_report(path: Path):
    """Read <=4MB SRT/VTT/v1 JSON as untrusted, read-only suggestions."""
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_REPORT_BYTES:
        raise ValueError('Rapor normal ve en fazla 4 MB büyüklüğünde dosya olmalı.')
    suffix = path.suffix.lower()
    if suffix not in ('.srt', '.vtt', '.json'):
        raise ValueError('SRT, VTT veya sürümlü JSON raporu seçin.')
    raw = path.read_bytes()
    if len(raw) > MAX_REPORT_BYTES:
        raise ValueError('Dosya boyutu sınırı aşıldı.')
    if suffix == '.srt':
        from AltyaziMotoru import read_srt
        _, entries = read_srt(path)
        cues = [{'start_ms': x['start'], 'end_ms': x['end'], 'source_text': x['text'],
                 'suggested_text': '', 'status': 'inceleme'} for x in entries]
        if len(cues)>MAX_CUES:raise ValueError('Rapor satır sınırı aşıldı.')
        return {'schema': SCHEMA, 'source': 'SRT', 'cues': cues, 'subtitle_sha256': None}
    from SrtBicimi import decode
    text, _ = decode(raw)
    if suffix == '.vtt':
        cues = _parse_vtt(text)
        if len(cues)>MAX_CUES:raise ValueError('Rapor satır sınırı aşıldı.')
        return {'schema': SCHEMA, 'source': 'VTT', 'cues': cues, 'subtitle_sha256': None}
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, UnicodeError):
        raise ValueError('JSON raporu okunamadı.') from None
    if not isinstance(data, dict) or data.get('schema') != SCHEMA:
        raise ValueError('Desteklenmeyen rapor şeması. Sürüm 1 gerekli.')
    fields = ('source_video_id', 'episode_id', 'language', 'model', 'source')
    for field in fields:
        if field in data: _str(data[field], 256)
    sha = data.get('subtitle_sha256')
    if sha is not None and (not isinstance(sha, str) or not re.fullmatch('[a-fA-F0-9]{64}', sha)):
        raise ValueError('Kaynak altyazı SHA-256 değeri geçersiz.')
    rows = data.get('cues')
    if not isinstance(rows, list) or len(rows) > MAX_CUES:
        raise ValueError('Rapor satır sayısı geçersiz.')
    cues = []
    for row in rows:
        if not isinstance(row, dict): raise ValueError('Rapor satırı geçersiz.')
        a, b = row.get('start_ms'), row.get('end_ms')
        if type(a) is not int or type(b) is not int or a < 0 or b <= a or b > 864000000:
            raise ValueError('Rapor zaman aralığı geçersiz.')
        cues.append({'start_ms': a, 'end_ms': b, 'source_text': _str(row.get('source_text', '')),
                     'suggested_text': _str(row.get('suggested_text', '')),
                     'status': _str(row.get('status', 'inceleme'), 50),
                     'kind': _str(row.get('kind', row.get('type', 'belirsiz')), 50)})
    return {'schema': SCHEMA, 'source': data.get('source','JSON'), 'cues': cues,
            'subtitle_sha256': sha.lower() if sha else None}


def matching_subtitle(report, subtitle_path):
    """Reports without a verified hash remain read-only; never allow unchecked proposals."""
    sha = report.get('subtitle_sha256')
    if not sha or not subtitle_path:
        return False
    p = Path(subtitle_path)
    if p.is_symlink() or not p.is_file():
        return False
    return hashlib.sha256(p.read_bytes()).hexdigest() == sha
