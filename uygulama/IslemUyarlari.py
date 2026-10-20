"""UI-free adapters for the preserved V24 engines."""
from pathlib import Path
import re

MANUAL = 'Elle cümle düzenlemesi'

def install_mkv_rules():
    """Compare equivalent ISO 639/BCP 47 tags without relaxing track checks."""
    import MKVIslem as engine
    if getattr(engine,'_qt_language_rules',False):return
    original=engine.language
    aliases={'tur':'tr','eng':'en','fra':'fr','fre':'fr','deu':'de','ger':'de'}
    def language(track):
        raw=original(track);return aliases.get(raw,raw)
    engine.language=language;engine._qt_language_rules=True

def install_manual_rules():
    from OnarmaOnizleme import Review
    if getattr(Review,'_qt_manual_rules',False): return
    old_problem,old_text,old_requires=Review.acceptance_problem,Review.cue_text,Review.requires_review
    def problem(review,p,replacement):
        if p.category!=MANUAL: return old_problem(review,p,replacement)
        cue=review.cues[p.cue]
        if p.start!=0 or p.end!=len(cue.text) or p.phrase!=cue.text: return 'Elle düzenlemenin kaynak cümlesi eşleşmiyor.'
        if not replacement.strip(): return 'Cümle tamamen boş olamaz.'
        if '-->' in replacement or re.search(r'\n[ \t]*\n',replacement.replace('\r\n','\n')): return 'Cümlede zaman kodu veya boş satır olamaz.'
        return ''
    def text(review,index):
        manual=[p for p in review.proposals if p.cue==index and p.category==MANUAL and p.decision=='Kabul']
        return manual[-1].replacement if manual else old_text(review,index)
    def requires(review,p): return False if p.category==MANUAL else old_requires(review,p)
    Review.acceptance_problem=problem; Review.cue_text=text; Review.requires_review=requires; Review._qt_manual_rules=True

def accept_sentence(review,proposal,replacement):
    from OnarmaOnizleme import Proposal
    install_manual_rules()
    cue=review.cues[proposal.cue]
    newline=re.search(r'\r\n|\r|\n',cue.text)
    replacement=replacement.replace('\r\n','\n').replace('\r','\n').replace('\n',newline.group() if newline else '\n')
    existing=next((p for p in review.proposals if p.cue==proposal.cue and p.category==MANUAL),None)
    manual=existing or Proposal(proposal.cue,MANUAL,cue.text,[replacement],0,len(cue.text),note='Cümlenin tamamı kullanıcı tarafından düzenlenip onaylandı.')
    issue=review.acceptance_problem(manual,replacement)
    if issue: raise ValueError(issue)
    if existing is None: review.proposals.append(manual)
    manual.choices=[replacement]; review.decide(manual,'Kabul',replacement)
    if proposal is not manual and proposal.decision!='Otomatik': proposal.decision='Reddet'; proposal.replacement=''
    return manual

def inspect_word_files(paths,cancel,progress,detailed=False):
    from WordBaglanti import word_session
    from WordDenetim import inspect_file,save_report,save_timing_report,InspectionCancelled
    from OnarmaOnizleme import Review
    install_manual_rules(); reviews=[]; rows=[]; timings=[]
    with word_session() as (word,details):
        for i,path in enumerate(paths):
            if cancel.is_set(): break
            progress(f'Word denetimi {i+1}/{len(paths)}: {Path(path).name}')
            review=Review.load(path); metrics={}
            try: _,found=inspect_file(word,review.path,progress=progress,cancelled=cancel.is_set,metrics=metrics,detailed_grammar=detailed,review=review)
            except InspectionCancelled: break
            review.add_rows(found); reviews.append(review); rows.extend(found); timings.append(metrics)
    report=save_report(rows) if reviews else None
    if timings: save_timing_report(timings)
    return dict(reviews=reviews,report=report,cancelled=cancel.is_set())

def mkv_scan(folder,cancel,progress):
    import MKVIslem as engine
    install_mkv_rules()
    from Kurtarma import scan
    folder=Path(folder)
    residue=scan(folder)
    if residue: raise ValueError(f'{len(residue)} kurtarma kalıntısı var. Önce Kurtarma Merkezi’ni kullanın.')
    executable=engine.find_mkvmerge(); result=[]
    files=sorted(p for p in folder.rglob('*') if p.is_file() and p.suffix.lower() in engine.EXTENSIONS and '.temp.' not in p.name.casefold() and '.failed.' not in p.name.casefold())
    for i,path in enumerate(files):
        if cancel.is_set(): break
        progress(f'Video taraması {i+1}/{len(files)}: {path.name}')
        job=dict(path=path,state='')
        try:
            data=engine.inspect(executable,path); kept,removed,unclear,default_id=engine.plan(data)
            defaults=[t for t in data.get('tracks',[]) if t.get('type')=='subtitles' and t.get('properties',{}).get('default_track',False)]
            default_ok=(default_id is None and not defaults) or (default_id is not None and len(defaults)==1 and defaults[0]['id']==default_id)
            state='Elle kontrol gerekli' if unclear else 'Zaten uygun' if path.suffix.lower()=='.mkv' and not removed and default_ok else 'Hazır'
            job.update(data=data,kept=kept,removed=removed,unclear=unclear,default_id=default_id,state=state)
        except Exception as exc: job['state']='Hata: '+str(exc)
        result.append(job)
    return result

def mkv_clean(jobs,cancel,progress):
    import MKVIslem as engine
    install_mkv_rules()
    from Kurtarma import scan
    executable=engine.find_mkvmerge(); results=[]
    for i,job in enumerate(jobs):
        if cancel.is_set(): break
        if job.get('state')!='Hazır': continue
        progress(f'MKV işlemi {i+1}/{len(jobs)}: {job["path"].name}')
        try:
            if scan(job['path'].parent): raise ValueError('İşlem kalıntısı bulundu; önce kurtarma taraması yapın.')
            engine.process(executable,job['path'],job['data'],job['kept'],job['removed'],job['default_id'])
            state='Tamamlandı'
        except Exception as exc: state='Hata: '+str(exc)
        results.append((str(job['path']),state))
    return results
