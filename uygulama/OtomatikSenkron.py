"""Conservative archive subtitle synchronization; originals are never overwritten.

Speech activity is a timing heuristic, not a measure of translation correctness.
Thresholds deliberately abstain on ambiguous, sparse or inconsistent material.
"""
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from AltyaziMotoru import read_srt, stamp
from AltyaziEsleme import VIDEO, SUB, plan
from GuvenliDosya import check_cancel, Cancelled, exclusive_write, atomic_write

RATE = 100
MAX_OFFSET = 120
SCALES = (1., 25/24, 24/25, 1001/1000, 1000/1001, 25/(24000/1001), (24000/1001)/25)
GENERATED = re.compile(r'\.MediAsist\.', re.I)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity(path):
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise ValueError('Kaynak normal bir dosya değil.')
    s = p.stat()
    return [s.st_size, s.st_mtime_ns, s.st_dev, s.st_ino]


def tools(*, resolver=None):
    from BilesenYollari import find_tool
    resolver = find_tool if resolver is None else resolver
    paths = [resolver('ffmpeg'), resolver('ffprobe')]
    if not all(paths):
        raise FileNotFoundError('Ses analizi bileşenleri eksik. Bileşenler ve sağlık kontrolü ekranını kontrol edin.')
    import numpy
    import webrtcvad
    from MediAsistFFT import FFTAligner
    return paths


def command(args, cancel=None, timeout=7200):
    """One owned process, no shell/console; cancellation reaps the decoder."""
    with tempfile.TemporaryFile() as errors, tempfile.TemporaryFile() as output:
        p = subprocess.Popen(list(map(str,args)), stdin=subprocess.DEVNULL, stdout=output,
                             stderr=errors, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        start = time.monotonic()
        try:
            while p.poll() is None:
                check_cancel(cancel)
                if time.monotonic()-start > timeout:
                    raise TimeoutError('Ses analizi zaman sınırını aştı.')
                time.sleep(.08)
            check_cancel(cancel)
            errors.seek(0)
            if p.returncode:
                raise RuntimeError('Medya okunamadı: '+errors.read()[-1200:].decode('utf8','replace'))
            output.seek(0)
            return output.read()
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=3)
                except subprocess.TimeoutExpired:p.kill();p.wait()


def speech_activity(video, cancel=None, progress=None):
    import numpy as np
    import webrtcvad
    ffmpeg, ffprobe = tools()
    probe = json.loads(command([ffprobe,'-v','error','-show_streams','-show_format','-of','json',video],cancel,120))
    streams = [s for s in probe.get('streams',[]) if s.get('codec_type')=='audio']
    streams = [s for s in streams if not s.get('disposition',{}).get('comment') and
               not s.get('disposition',{}).get('visual_impaired') and
               not re.search(r'commentary|director|yorum|audio.?description|sesli betim',s.get('tags',{}).get('title',''),re.I)]
    if not streams:raise ValueError('Uygun konuşma ses kanalı bulunamadı.')
    duration=float(probe.get('format',{}).get('duration',0))
    if not 0<duration<=8*3600:raise ValueError('Video süresi belirlenemedi veya 8 saat sınırını aşıyor.')
    stream = next((s for s in streams if s.get('disposition',{}).get('default')),streams[0])
    if progress:progress('Speech timestamps are decoded as a stream: '+Path(video).name)
    vad=webrtcvad.Vad(2);flags=bytearray();pending=bytearray();started=time.monotonic()
    errors=tempfile.TemporaryFile();proc=None;stop_monitor=threading.Event();timed_out=threading.Event()
    try:
        proc=subprocess.Popen([ffmpeg,'-nostdin','-v','error','-i',str(video),'-map',f"0:{stream['index']}",
            '-vn','-sn','-dn','-ac','1','-ar','16000','-f','s16le','pipe:1'],stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=errors,bufsize=0,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        def monitor():
            while not stop_monitor.wait(.05):
                if cancel is not None and cancel.is_set():proc.kill();return
                if time.monotonic()-started>7200:timed_out.set();proc.kill();return
        monitor_thread=threading.Thread(target=monitor,name='MediAsist-speech-cancel',daemon=True)
        monitor_thread.start()
        while True:
            chunk=proc.stdout.read(4096)
            if not chunk:break
            pending.extend(chunk)
            while len(pending)>=960:
                frame=bytes(pending[:960]);del pending[:960]
                flags.extend((int(vad.is_speech(frame,16000)),)*3)
        proc.wait();stop_monitor.set();monitor_thread.join(timeout=1)
        check_cancel(cancel)
        if timed_out.is_set():raise TimeoutError('Audio analysis exceeded the time limit.')
        if proc.returncode:
            errors.seek(0)
            raise RuntimeError('Media decode failed: '+errors.read()[-1200:].decode('utf8','replace'))
    finally:
        stop_monitor.set()
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
            if proc.stdout is not None:proc.stdout.close()
        errors.close()
    if not flags:raise ValueError('Audio is empty or cannot be decoded.')
    return np.frombuffer(flags,dtype=np.bool_), f"Channel {stream['index']} - {stream.get('tags',{}).get('language','language unspecified')}"

def mask(cues, length, scale=1., offset=0.):
    import numpy as np
    result=np.zeros(length,dtype=bool)
    for cue in cues:
        first=round((cue['start']/1000*scale+offset)*RATE)
        last=round((cue['end']/1000*scale+offset)*RATE)
        if last>0 and first<length:result[max(0,first):min(length,last)]=True
    return result


def correlation(a,b):
    import numpy as np
    a=np.asarray(a,dtype=float);b=np.asarray(b,dtype=float)
    if len(a)<100 or np.std(a)<.03 or np.std(b)<.03:return 0.
    return float(np.corrcoef(a,b)[0,1])


def assess(cues, speech, cancel=None):
    """FFT proposal + normalized score + five independent local residual checks."""
    import numpy as np
    from MediAsistFFT import FFTAligner
    if len(cues)<60 or (cues[-1]['end']-cues[0]['start'])<300000:
        return dict(state='İnceleme gerekli',reason='Yeterli uzunlukta konuşma/metin yok (en az 60 satır ve 5 dakika).')
    if any(cues[i]['start']<cues[i-1]['start'] for i in range(1,len(cues))):
        return dict(state='İnceleme gerekli',reason='Altyazı zaman sırası bozuk.')
    length=len(speech)
    if length>RATE*60*60*8:raise ValueError('Tek dosya için en fazla 8 saat destekleniyor.')
    if sum(speech)<30*RATE:return dict(state='İnceleme gerekli',reason='Yeterli konuşma tespit edilmedi.')
    original=mask(cues,length)
    before=correlation(speech,original)
    proposals=[]
    for scale in SCALES:
        check_cancel(cancel)
        sub=mask(cues,length,scale)
        offset=FFTAligner(max_offset_samples=MAX_OFFSET*RATE).fit_transform(speech,sub)/RATE
        aligned=mask(cues,length,scale,offset)
        proposals.append((correlation(speech,aligned),scale,offset,aligned))
    best=max(p[0] for p in proposals)
    # Small score differences do not justify an extra clock-rate correction.
    # Prefer the simpler near-tied model, then require local consistency.
    score,scale,offset,aligned=min((p for p in proposals if p[0]>=best-.015),key=lambda p:(abs(p[1]-1),-p[0]))
    result=dict(score=round(score,4),before=round(before,4),scale=scale,offset=offset)
    reasons=[]
    if score<.55:reasons.append('Ses–metin zaman uyumu yeterince güçlü değil.')
    if abs(offset)>MAX_OFFSET-2:reasons.append('Kayma arama sınırında.')
    if min(c['start']*scale+offset*1000 for c in cues)<0:reasons.append('Sonuçta negatif zaman oluşuyor.')
    if max(c['end']*scale+offset*1000 for c in cues)>length/RATE*1000+500:
        reasons.append('Altyazı video süresini aşıyor; farklı kurgu olabilir.')
    start=max(0,round((cues[0]['start']/1000*scale+offset)*RATE))
    end=min(length,round((cues[-1]['end']/1000*scale+offset)*RATE))
    windows=[]
    if end>start:
        for indexes in np.array_split(np.arange(start,end),5):
            check_cancel(cancel)
            a=speech[indexes];b=aligned[indexes]
            if len(a)<30*RATE or not .04<float(np.mean(a))<.9 or not .04<float(np.mean(b))<.9:continue
            trim=2*RATE
            candidates=[(correlation(a[trim:-trim],b[trim-d:len(b)-trim-d]),d) for d in range(-trim,trim+1,5)]
            peak=max(p[0] for p in candidates)
            # Near-tied local peaks cannot establish a precise residual.
            local_score,residual=min((p for p in candidates if p[0]>=peak-.015),key=lambda p:abs(p[1]))
            windows.append(dict(residual=residual/RATE,score=round(correlation(a,b),4),peak_gain=round(peak-correlation(a[trim:-trim],b[trim:-trim]),4)))
    result['windows']=windows
    if len(windows)<4:reasons.append('Başlangıç/orta/son için yeterli doğrulama penceresi yok.')
    elif any(abs(w['residual'])>.35 or w['score']<.35 for w in windows):
        reasons.append('Bölgesel kontroller tutarsız; farklı kurgu veya değişken kayma olabilir.')
    # Alternate distant offsets catch recurring/periodic audio patterns.
    for delta in (-10,-5,-2,2,5,10):
        if score-correlation(speech,mask(cues,length,scale,offset+delta))<.04:
            reasons.append('Birden fazla zaman kayması benzer uyum veriyor.');break
    changed=max(abs(c['start']*(scale-1)+offset*1000) for c in cues)>.15*1000
    if changed and score-before<.08:reasons.append('Önerilen düzeltme yeterli iyileşme sağlamıyor.')
    if reasons:return dict(result,state='İnceleme gerekli',reason=' '.join(reasons))
    output=copy.deepcopy(cues)
    for c in output:
        c['start']=round(c['start']*scale+offset*1000);c['end']=round(c['end']*scale+offset*1000)
    from AltyaziAraclari import validate_cues
    validate_cues(output)
    return dict(result,state='Kayda uygun' if changed else 'Uyumlu görünüyor',
                reason='Beş bölge kontrolü ve zaman sınırları uygun. Bu sonuç doğruluk yüzdesi değildir.',cues=output)


def encode(cues):
    return ('\r\n\r\n'.join(f"{i+1}\r\n{stamp(c['start'])} --> {stamp(c['end'])}\r\n{c['text'].replace(chr(10),chr(13)+chr(10))}" for i,c in enumerate(cues))+'\r\n').encode('utf-8-sig')


def inventory(folder,cancel=None):
    folder=Path(folder).resolve();videos=[];subs=[]
    for root,dirs,files in os.walk(folder,followlinks=False):
        check_cancel(cancel);parent=Path(root)
        dirs[:]=[d for d in dirs if not (parent/d).is_symlink() and not (hasattr(parent/d,'is_junction') and (parent/d).is_junction())]
        for name in sorted(files):
            p=parent/name
            if p.is_symlink() or GENERATED.search(name):continue
            if p.suffix.lower() in VIDEO:videos.append(p)
            elif p.suffix.lower() in SUB:subs.append(p)
    from collections import defaultdict
    from AltyaziEsleme import episode,title,suffix_tags
    by_stem=defaultdict(list);by_episode=defaultdict(list)
    for video in videos:
        by_stem[video.stem.casefold()].append(video)
        number=episode(video)
        if number:by_episode[(title(video),number)].append(video)
    rows=[]
    for sub in sorted(subs):
        check_cancel(cancel)
        tags=suffix_tags(sub);stem=sub.stem[:-len(tags)] if tags else sub.stem
        candidates=by_stem.get(stem.casefold(),[]) or by_episode.get((title(sub),episode(sub)),[])
        local=[v for v in candidates if v.parent==sub.parent]
        row=plan(local or candidates,[sub])[0]
        rows.append(dict(source=str(sub),video=str(row['video']) if row['video'] else '',state='Bekliyor',reason=row['state']))
    return rows


def analyze(folder,report_root,cancel=None,progress=None):
    tools()
    report_root=Path(report_root);report_root.mkdir(parents=True,exist_ok=True)
    job=Path(tempfile.mkdtemp(prefix='Senkron_',dir=report_root))
    result=dict(folder=str(Path(folder).resolve()),rows=[],cancelled=False,report=str(job/'rapor.json'),engine='FFsubsync FFT + WebRTC VAD; conservative checks v1')
    try:
        rows=inventory(folder,cancel)
        # Group by video to decode each audio track only once.
        rows.sort(key=lambda r:(r['video'],r['source']))
        cached_video=None;speech=None;audio_error='';stream=''
        for index,row in enumerate(rows):
            check_cancel(cancel)
            if progress:progress(f"{index+1}/{len(rows)} · {Path(row['source']).name}")
            result['rows'].append(row)
            try:
                if not row['video']:
                    row.update(state='Eşleşme gerekli',reason='Tek ve güvenilir video eşleşmesi bulunamadı.');continue
                if Path(row['source']).suffix.lower()!='.srt':
                    row.update(state='Desteklenmiyor',reason='Otomatik senkron ilk sürümde yalnız SRT işler.');continue
                if Path(row['source']).stat().st_size>20*1024*1024:raise ValueError('Altyazı 20 MB sınırını aşıyor.')
                raw,cues=read_srt(row['source']);row['source_hash']=digest(raw);row['video_identity']=identity(row['video'])
                if cached_video!=row['video']:
                    cached_video=row['video'];speech=None;audio_error=''
                    try:speech,stream=speech_activity(row['video'],cancel,progress)
                    except Cancelled:raise
                    except Exception as exc:audio_error=str(exc)
                if audio_error:raise ValueError(audio_error)
                if identity(row['video'])!=row['video_identity']:raise ValueError('Video analiz sırasında değişti.')
                assessment=assess(cues,speech,cancel);output=assessment.pop('cues',None);row.update(assessment,stream=stream)
                if digest(Path(row['source']).read_bytes())!=row['source_hash']:raise ValueError('Altyazı analiz sırasında değişti.')
                if row['state']=='Kayda uygun':
                    candidate=job/f'{index:06}.MediAsist.oneri.srt';data=encode(output);exclusive_write(candidate,data)
                    _,verified=read_srt(candidate)
                    if len(verified)!=len(cues) or [c['text'] for c in verified]!=[c['text'] for c in cues]:raise ValueError('Metin bütünlüğü doğrulanamadı.')
                    row.update(candidate=str(candidate),candidate_hash=digest(data))
            except Cancelled:raise
            except Exception as exc:row.update(state='İnceleme gerekli',reason=str(exc));row.pop('candidate',None)
            finally:atomic_write(job/'rapor.json',json.dumps(result,ensure_ascii=False,indent=2).encode('utf8'))
    except Cancelled:result['cancelled']=True
    finally:atomic_write(job/'rapor.json',json.dumps(result,ensure_ascii=False,indent=2).encode('utf8'))
    return result


def publish(rows,cancel=None,progress=None,report_path=None):
    results=[]
    for row in rows:
        try:
            check_cancel(cancel)
            if row.get('state')!='Kayda uygun':raise ValueError('Bu sonuç otomatik kayda uygun değil.')
            source=Path(row['source']);candidate=Path(row['candidate'])
            if digest(source.read_bytes())!=row['source_hash'] or identity(row['video'])!=row['video_identity']:
                raise ValueError('Kaynaklar analizden sonra değişti; yeniden analiz edin.')
            data=candidate.read_bytes()
            if digest(data)!=row['candidate_hash']:raise ValueError('Öneri dosyası değişti; yeniden analiz edin.')
            _,old=read_srt(source);_,new=read_srt(candidate)
            if len(old)!=len(new) or [c['text'] for c in old]!=[c['text'] for c in new]:raise ValueError('Altyazı metni farklı; kayıt engellendi.')
            for version in range(1,100000):
                target=source.with_name(source.stem+f'.MediAsist.senkron.v{version}.srt')
                try:check_cancel(cancel);exclusive_write(target,data);break
                except FileExistsError:continue
            else:raise ValueError('Çıktı adı bulunamadı.')
            if progress:progress('Yeni altyazı kaydedildi: '+str(target))
            row['state']='Kaydedildi';row['output']=str(target)
            results.append(dict(source=str(source),output=str(target),ok=True))
        except Cancelled:break
        except Exception as exc:results.append(dict(source=row.get('source',''),ok=False,error=str(exc)))
        finally:
            if report_path:atomic_write(report_path,json.dumps(results,ensure_ascii=False,indent=2).encode('utf8'))
    return results
