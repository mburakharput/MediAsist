"""Read-only missing-episode source search. Never downloads media or runs page scripts."""
import re,time,threading
from dataclasses import dataclass,field
from html.parser import HTMLParser
from urllib.parse import urlparse,urljoin,urlencode,unquote,parse_qs
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
from DiziAdlari import identity,search_queries

SOURCES={'search.rlsbb.to','post.rlsbb.to','rlsbb.to'}
FILE_HOSTS={'megaup.net','mega.nz','uploady.io','nitroflare.com','rapidgator.net','gofile.io','katfile.com','katfile.co','usersdrive.com','ddownload.com','hexload.com','clickupload.click','send.now','fileserve.com','fast-down.com','mdiaload.com','vikingfile.com'}
MAX_HTML=2_500_000
class Cancelled(Exception):pass

def source_url(url):
    p=urlparse(url)
    if p.scheme!='https' or p.hostname not in SOURCES or p.username or p.password or p.port not in (None,443):raise ValueError('Kaynak adresi desteklenmiyor.')
    return p._replace(fragment='').geturl()

class Redirects(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        source_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

class SourceClient:
    def __init__(self):self.cache={};self.last=0;self.opener=build_opener(Redirects())
    def get(self,url,cancel=None):
        url=source_url(url);now=time.monotonic()
        if cancel and cancel.is_set():raise Cancelled()
        hit=self.cache.get(url)
        if hit and now-hit[0]<600:return hit[1]
        delay=max(0,.6-(now-self.last))
        if cancel:
            if cancel.wait(delay):raise Cancelled()
        elif delay:time.sleep(delay)
        self.last=time.monotonic()
        try:
            request=Request(url,headers={'User-Agent':'MediAsist/1.0','Accept':'text/html'})
            with self.opener.open(request,timeout=15) as response:
                final=source_url(response.geturl());kind=response.headers.get_content_type()
                if kind not in ('text/html','application/xhtml+xml','text/plain'):raise ValueError('Kaynak HTML sayfası göndermedi.')
                chunks=[];size=0
                while True:
                    if cancel and cancel.is_set():raise Cancelled()
                    chunk=response.read(65536)
                    if not chunk:break
                    size+=len(chunk)
                    if size>MAX_HTML:raise ValueError('Kaynak sayfa çok büyük.')
                    chunks.append(chunk)
                try:html=b''.join(chunks).decode(response.headers.get_content_charset() or 'utf8',errors='replace')
                except LookupError:html=b''.join(chunks).decode('utf8',errors='replace')
        except HTTPError as e:raise ValueError(f'Kaynak HTTP {e.code} hatası verdi; arama sayfasını tarayıcıda açabilirsiniz.') from e
        except (URLError,TimeoutError,OSError) as e:raise ValueError('Kaynağa bağlanılamadı: '+str(e)) from e
        if re.search(r'Just a moment|Checking your browser|cf-chl-widget|cf-chl-opt',html[:16000],re.I):raise ValueError('Kaynak robot doğrulaması istiyor; tarayıcıda açın.')
        result=dict(url=final,html=html)
        if len(self.cache)>=24:self.cache.pop(next(iter(self.cache)))
        self.cache[url]=(time.monotonic(),result);return result

@dataclass
class Node:
    tag:str;attrs:dict=field(default_factory=dict);parent:object=None;children:list=field(default_factory=list)
    def text(self):
        if self.tag in ('script','style','noscript'):return ''
        return ''.join(c if isinstance(c,str) else c.text() for c in self.children)
    def walk(self):
        for c in self.children:
            if isinstance(c,Node):yield c;yield from c.walk()

class Page(HTMLParser):
    def __init__(self,html):
        super().__init__(convert_charrefs=True);self.root=Node('root');self.stack=[self.root];self.count=0;self.feed(html)
    def handle_starttag(self,tag,attrs):
        self.count+=1
        if self.count>40000 or len(self.stack)>128:raise ValueError('Kaynak HTML yapısı sınırı aşıldı.')
        if tag in ('p','li','tr') and self.stack[-1].tag==tag:self.stack.pop()
        node=Node(tag,dict(attrs),self.stack[-1]);self.stack[-1].children.append(node)
        if tag not in ('br','hr','img','input','meta','link','source','wbr','area','base','embed','param','track','col'):self.stack.append(node)
    def handle_startendtag(self,tag,attrs):self.handle_starttag(tag,attrs);self.handle_endtag(tag)
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,0,-1):
            if self.stack[i].tag==tag:self.stack=self.stack[:i];break
    def handle_data(self,data):self.stack[-1].children.append(data)

SIGNATURE=re.compile(r'^(.*?)[. _-]+S(\d{1,2})(?:E(\d{1,3})(-E?\d{1,3}|(?:E\d{1,3})*)?)?(?=[. _-]|$)',re.I)

def signature(text):
    m=SIGNATURE.match(text.strip())
    if not m:return None
    title=re.sub(r'[._]+',' ',m[1]).strip();year=re.search(r'[ (]((?:19|20)\d{2})\)?$',title)
    year_value=year[1] if year else ''
    if year:title=title[:year.start()].strip()
    numbers=[]
    if m[3]:
        first=int(m[3]);tail=m[4] or '';numbers=[first]
        if tail.startswith('-'):
            last=int(re.sub(r'\D','',tail))
            if last<first or last-first>100:return None
            numbers=list(range(first,last+1))
        else:numbers += [int(x) for x in re.findall(r'E(\d+)',tail,re.I)]
    return dict(title=title,year=year_value,season=int(m[2]),episodes=numbers,end=m.end())

def parse_release(text):
    if not isinstance(text,str) or len(text)>520:return None
    name=text.strip().lstrip('+-–⊕⊖ ');name=re.sub(r'\.html$','',name,flags=re.I)
    numeric=re.search(r'\.(\d{3})$',name);part=int(numeric[1]) if numeric else None
    if numeric:name=name[:-4]
    name=re.sub(r'\.(?:mkv|mp4|avi|rar|zip|7z|torrent)$','',name,flags=re.I)
    volume=re.search(r'[. _-]+part[. _-]*(\d+)(?:[. _-]+of[. _-]*(\d+))?$',name,re.I)
    total=None
    if volume:part=int(volume[1]);total=int(volume[2]) if volume[2] else None;name=name[:volume.start()]
    group=re.search(r'-([A-Za-z0-9]+)$',name);sig=signature(name)
    if not sig or not group:return None
    tail=name[sig['end']:group.start()];tokens=re.split(r'[. _-]+',tail.upper())
    def find(pattern):
        m=re.search(pattern,tail,re.I);return m[1].lower() if m else ''
    codec='h265' if re.search(r'x265|h[. ]?265|hevc',tail,re.I) else 'h264' if re.search(r'x264|h[. ]?264|avc',tail,re.I) else 'av1' if re.search(r'\bav1\b',tail,re.I) else ''
    source=find(r'(WEB[. _-]?Rip|WEB[. _-]?DL|BluRay|BRRip|HDTV|WEB)');source=re.sub(r'[^a-z0-9]','',source)
    return dict(sig,name=name,part=part,part_total=total,group=group[1].upper(),resolution=find(r'(\d{3,4}p)'),bit=find(r'(\d{1,2}bit)'),codec=codec,channels=find(r'(\d(?:\.\d)?CH)'),source=source,languages=','.join(sorted({t for t in tokens if t in ('ENG','TUR','FRA','FRE','GER','DEU','SPA','ITA','JPN','KOR','HIN','RUS')})),dual='dual' if 'DUAL' in tokens else '',archive_key=identity(name))

def _link_info(value,base):
    url=urljoin(base,value);p=urlparse(url);host=(p.hostname or '').lower()
    if p.username or p.password:return None
    if p.scheme=='magnet':
        if not any(re.fullmatch(r'urn:btih:(?:[a-f0-9]{40}|[a-z2-7]{32})',x,re.I) for x in parse_qs(p.query).get('xt',[])):return None
        return dict(url=url,host='Magnet',transport='torrent')
    if p.scheme!='https' or p.port not in (None,443) or re.search(r'/undef(?:/|$)',p.path,re.I):return None
    if host=='protected.to' and re.fullmatch(r'/f-[a-f0-9]+/?',p.path,re.I):return dict(url=url,host=host,transport='intermediary')
    if host=='www.limetorrents.info' and p.path.startswith('/search/all/'):return dict(url=url,host=host,transport='torrent_search')
    if p.path.lower().endswith('.torrent'):return dict(url=url,host=host,transport='torrent_file')
    known=next((h for h in FILE_HOSTS if host==h or host.endswith('.'+h)),None)
    return dict(url=url,host=known,transport='file') if known else None

def link_info(value,base):
    try:return _link_info(value,base)
    except (ValueError,TypeError):return None

FIELDS={'resolution':'çözünürlük','bit':'bit derinliği','codec':'kodek','channels':'ses kanalı','source':'kaynak türü','group':'yayıncı','languages':'ses dili','dual':'çift ses'}

def classify(job,release,allow_pack=False):
    if identity(job['title'])!=identity(release['title']) or job['season']!=release['season']:return None
    if job.get('year') and release['year'] and job['year']!=release['year']:return None
    pack=not release['episodes']
    if pack and not allow_pack:return None
    if not pack and job['episode'] not in release['episodes']:return None
    differs=[FIELDS[k] for k,v in job.get('preferences',{}).items() if v and release.get(k,'').casefold()!=str(v).casefold()]
    if job.get('year') and not release['year']:differs.append('yapım yılı kaynakta yok')
    return dict(kind='pack' if pack else 'alternative' if differs else 'match',differs=differs)

def parse_page(html,base,job,allow_pack=False):
    page=Page(html);found=[];posts=[];seen=set()
    for anchor in (n for n in page.root.walk() if n.tag=='a'):
        href=anchor.attrs.get('href','');address=link_info(href,base)
        if address and address['url'] not in seen:
            p=urlparse(address['url']);text=parse_qs(p.query).get('dn',[''])[0] if p.scheme=='magnet' else unquote(p.path.rsplit('/',1)[-1]);release=parse_release(text)
            block=anchor
            while block.parent and block.tag not in ('p','li','tr'):block=block.parent
            if not release and block.tag in ('p','li','tr') and len(block.text())<2500:
                names={r['name']:r for n in block.walk() if n.tag in ('strong','b','h3','h4') and (r:=parse_release(n.text().strip()))}
                if len(names)==1:release=next(iter(names.values()))
            if address['transport']=='intermediary' and not re.fullmatch(r'(UPLOADY|NITROFLARE|RAPIDGATOR|MEGAUP|GOFILE|KATFILE)(?:\s+Backup)?',anchor.text().strip(),re.I):continue
            match=classify(job,release,allow_pack) if release else None
            if match:
                seen.add(address['url']);found.append(dict(address,**match,name=release['name'],part=release['part'],part_total=release['part_total'],archive_key=release['archive_key'],source_url=base))
        p=urlparse(urljoin(base,href));heading=anchor.parent
        if p.scheme=='https' and p.hostname in ('post.rlsbb.to','rlsbb.to') and p.path!='/' and not p.query and heading and (heading.tag in ('h1','h2','h3') or 'entry-title' in heading.attrs.get('class','')):
            sig=signature(anchor.text().strip())
            if sig and identity(sig['title'])==identity(job['title']) and sig['season']==job['season'] and (job['episode'] in sig['episodes'] or (allow_pack and not sig['episodes'])):posts.append(p._replace(fragment='').geturl())
    return found,list(dict.fromkeys(posts))[:3]

def make_jobs(rows,limit=5000):
    jobs=[];seen=set();omitted=0
    for row in rows:
        if row.get('kind')!='Dizi' or row.get('match_status')!='Eşleşti':continue
        sample=parse_release(row.get('sample_release','')) or {}
        for season,episode in row.get('missing',[]):
            key=(row.get('show_id') or identity(row['title']),row.get('year',''),int(season),int(episode))
            if key in seen:continue
            seen.add(key)
            if len(jobs)>=limit:omitted+=1;continue
            jobs.append(dict(id=len(jobs),title=row['title'],year=row.get('year',''),season=int(season),episode=int(episode),preferences={k:sample.get(k,'') for k in FIELDS}))
    return jobs,omitted

def query_url(title,season,episode=None):return 'https://search.rlsbb.to/?'+urlencode({'s':title+f' S{season:02}'+(f'E{episode:02}' if episode is not None else '')})

def run_search(jobs,cancel,progress,client=None,include_packs=True):
    if len(jobs)>100:raise ValueError('Bir aramada en fazla 100 bölüm seçin.')
    client=client or SourceClient();out=[];pack_cache={}
    for index,job in enumerate(jobs):
        if cancel.is_set():break
        code=f"S{job['season']:02}E{job['episode']:02}";progress(f"Kaynak araması {index+1}/{len(jobs)}: {job['title']} {code}")
        results=[];errors=[];search_url=query_url(job['title'],job['season'],job['episode'])
        def search_one(url,pack):
            page=client.get(url,cancel);items,posts=parse_page(page['html'],page['url'],job,pack);results.extend(items)
            for post in posts:
                if cancel.is_set():raise Cancelled()
                try:
                    source=client.get(post,cancel);items,_=parse_page(source['html'],source['url'],job,pack);results.extend(items)
                except (ValueError,URLError) as e:errors.append(str(e))
        try:
            for title in search_queries(job['title'])[:2]:
                search_one(query_url(title,job['season'],job['episode']),False)
                if results:break
            if include_packs:
                key=(identity(job['title']),job.get('year',''),job['season'],tuple(sorted(job.get('preferences',{}).items())))
                if key not in pack_cache:
                    start=len(results);search_one(query_url(job['title'],job['season']),True)
                    pack_cache[key]=[r for r in results[start:] if r['kind']=='pack']
                results.extend(pack_cache.get(key,[]))
        except Cancelled:break
        except (ValueError,URLError) as e:errors.append(str(e))
        unique={r['url']:r for r in results};results=sorted(unique.values(),key=lambda r:({'match':0,'alternative':1,'pack':2}[r['kind']],r['host'],r.get('part') or 0))
        out.append(dict(job=job,results=results,errors=list(dict.fromkeys(errors)),search_url=search_url))
    return dict(items=out,cancelled=cancel.is_set())
