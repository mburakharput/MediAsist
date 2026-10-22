"""Shared explicit SRT decoding, including Turkish legacy subtitles."""
def decode(raw):
    if raw.startswith((b'\xff\xfe',b'\xfe\xff')):
        return raw.decode('utf-16'),'utf-16'
    for encoding in ('utf-8-sig','cp1254'):
        try:
            text=raw.decode(encoding)
            return text,('utf-8' if encoding=='utf-8-sig' and not raw.startswith(b'\xef\xbb\xbf') else encoding)
        except UnicodeDecodeError:pass
    raise ValueError('SRT kodlaması okunamadı.')

def remove_empty_blocks(content):
    import re
    parts=[]
    for block in re.split(r'\r?\n[ \t]*\r?\n',content.strip()):
        lines=block.splitlines()
        if len(lines)>2 and any(line.strip() for line in lines[2:]):parts.append(block)
    if not parts:raise ValueError('Temizleme sonrası altyazı metni kalmadı; çıktı kaydedilmedi.')
    newline='\r\n' if '\r\n' in content else '\n'
    return (newline*2).join(parts)+newline
