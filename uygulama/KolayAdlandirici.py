
import json
import queue
import re
import threading
import tkinter as tk
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path
from tkinter import ttk, filedialog, messagebox

EXTENSIONS = {".mkv", ".mp4", ".avi", ".m4v", ".ts", ".wmv", ".mov", ".webm"}

EPISODE = re.compile(
    r"^(.*?)\s*[.\s_-]+(?:S(\d{1,2}))?E(\d{1,3})(?!\d)(.*)$",
    re.I
)

TECH = re.compile(
    r"^(?:\d{3,4}p|4K|8K|10bit|8bit|WEBRip|WEB-DL|"
    r"WEB|BluRay|BDRip|BRRip|HDTV|DVDRip|"
    r"HDR10\+?|HDR|DV|DoVi|"
    r"\d+(?:\.\d+)?CH|DDP?\d*(?:\.\d+)?|"
    r"DD\+|DTS|TrueHD|Atmos|AAC|AC3|"
    r"HEVC|AVC|H264|H265|x264|x265|AV1)$",
    re.I
)

def normalize(value):
    import unicodedata
    value=unicodedata.normalize('NFKC',str(value)).casefold().replace('ı','i')
    return re.sub(r'[^\w]','',value,flags=re.UNICODE)

def safe_title(value):
    value = re.sub(r'[<>:"/\\|?*]', "", value)
    return re.sub(r"\s+", ".", value.strip()).strip(".")

class EpisodeLookupError(ValueError):
    def __init__(self,message,candidates=None):
        super().__init__(message);self.candidates=candidates or []

_TVMAZE_CACHE={}

def fetch_tvmaze(url):
    import time,copy
    now=time.monotonic();cached=_TVMAZE_CACHE.get(url)
    if cached and now-cached[0]<900:return copy.deepcopy(cached[1])
    request=urllib.request.Request(url,headers={'User-Agent':'MediAsist/1.0'})
    with urllib.request.urlopen(request,timeout=15) as response:data=json.load(response)
    if len(_TVMAZE_CACHE)>512:_TVMAZE_CACHE.clear()
    _TVMAZE_CACHE[url]=(now,copy.deepcopy(data))
    return data

def search_series(name, allow_suggestions=False):
    from DiziAdlari import search
    return search(name,fetch_tvmaze,allow_suggestions)

def season_dates(seasons, episodes=()):
    """Season-specific dates only. Never copy the show's overall span."""
    from datetime import date
    def parsed(value):
        try:
            result = date.fromisoformat(value)
            return result if result <= date.today() else None
        except (TypeError, ValueError):
            return None
    result = {}
    seasons = list(seasons)
    listed = {s.get("number") for s in seasons}
    seasons += [dict(number=n) for n in sorted({e.get("season") for e in episodes if isinstance(e.get("season"), int)} - listed)]
    for season in seasons:
        number = season.get('number')
        if number is None:
            continue
        first, last = parsed(season.get('premiereDate')), parsed(season.get('endDate'))
        rows = [e for e in episodes if e.get('season') == number]
        aired = [parsed(e.get('airdate')) for e in rows]
        known = [d for d in aired if d]
        if not first and known:
            first = min(known)
        # A missing/future episode date cannot establish a completed season.
        if not last and rows and len(known) == len(rows):
            last = max(known)
        result[int(number)] = dict(season_first=str(first.year) if first else '',
                                   season_last=str(last.year) if last else '')
    return result


def series_years(show_id):
    """Only published series/season dates; no guessed series end years."""
    from datetime import date
    if not str(show_id).isdigit() or int(show_id)<=0:raise ValueError('Geçersiz dizi kimliği')
    def year(value):
        try:return str(date.fromisoformat(value).year) if value else ''
        except (TypeError,ValueError):return ''
    show=fetch_tvmaze(f'https://api.tvmaze.com/shows/{int(show_id)}')
    seasons=fetch_tvmaze(f'https://api.tvmaze.com/shows/{int(show_id)}/seasons')
    dates=season_dates(seasons)
    if not dates or any(not d['season_first'] or not d['season_last'] for d in dates.values()):
        try:
            episodes=fetch_tvmaze(f'https://api.tvmaze.com/shows/{int(show_id)}/episodes?specials=1')
        except Exception:
            episodes=[]  # Keep valid season metadata if the fallback is unavailable.
        dates=season_dates(seasons,episodes)
    first,last=year(show.get('premiered')),year(show.get('ended'))
    return {'show':show,'series':dict(year=first,start_year=first,end_year=last),'seasons':dates}


def episode_title(show, season, episode, year=None, show_id=None):
    suffix=re.fullmatch(r'(.+?)\s+\(?((?:19|20)\d{2})\)?',show)
    explicit_year=str(year).strip() if year is not None else None
    if explicit_year and not re.fullmatch(r'(?:19|20)\d{2}',explicit_year):
        raise EpisodeLookupError('Dizi başlangıç yılı dört haneli olmalı.')
    base,year=(suffix.group(1).strip(),suffix.group(2)) if suffix else (show,None)
    year=explicit_year or year
    if show_id is None:
        matches=search_series(base)
        if year:
            dated=[item for item in matches if str(item.get('premiered') or '')[:4]==year]
            if dated:matches=dated
            else:
                exact=search_series(show) if not explicit_year else []
                if len(exact)==1:matches=exact
                else:raise EpisodeLookupError(f'{base}: {year} yılına ait dizi kesin eşleştirilemedi. Listeden doğru diziyi seçin.',matches)
        if len(matches)!=1:
            raise EpisodeLookupError('Aynı adlı diziler bulundu. Kanal ve başlangıç tarihine göre doğru diziyi seçin.' if matches else 'Dizi güvenle eşleştirilemedi. Dizi eşleştir düğmesiyle arama sonuçlarından doğru kaydı seçin.',matches)
        show_id=matches[0]['id']
    if not str(show_id).isdigit() or int(show_id)<=0:raise EpisodeLookupError('Geçersiz dizi kimliği; eşleştirmeyi yeniden yapın.')
    url=f'https://api.tvmaze.com/shows/{int(show_id)}/episodebynumber?season={int(season)}&number={int(episode)}'
    try:return fetch_tvmaze(url)['name']
    except urllib.error.HTTPError as exc:
        if exc.code==404:raise EpisodeLookupError(f'Seçilen dizide S{int(season):02}E{int(episode):02} henüz bulunamadı. Bölüm adı korunuyor.') from exc
        raise

def analyze(path, override=None, episode_name=None, read_media=False, rip_source=None, show_name=None, show_year=None, show_id=None):
    match = EPISODE.match(path.stem)

    if not match:
        raise ValueError("S01E01 veya E01 biçiminde bölüm numarası bulunamadı")

    raw_show, season, episode, remainder = match.groups()
    show = re.sub(r"[._]+", " ", raw_show).strip()
    if not show:
        raise ValueError("Dizi adı bulunamadı")

    if show_name is not None:
        show = show_name.strip()
        if not show:raise ValueError("Dizi adı boş olamaz")

    season = int(season) if season is not None else 1
    episode = int(episode)

    # Dosyanın sonundaki release/kaynak etiketini ayır.
    source = ""
    remainder = remainder.strip(" ._- ")

    group = re.search(r"-([A-Za-z0-9][A-Za-z0-9.]*)$", remainder)
    if group and (not read_media or any(TECH.fullmatch(t) for t in re.split(r'[.\s]+',remainder[:group.start()]))):
        source = group.group(1)
        remainder = remainder[:group.start()]

    if not source:
        from Profiller import release_group
        source=release_group(path)
        if source and remainder.endswith(source):
            remainder=remainder[:-len(source)].rstrip(' ._-')

    # Teknik alanın başladığı noktayı bul.
    tokens = [x for x in re.split(r"[.\s]+", remainder) if x]

    start = next(
        (i for i, token in enumerate(tokens)
         if TECH.fullmatch(token)),
        None
    )

    if start is None and tokens and not read_media:
        raise ValueError("Teknik bilgiler güvenle ayrılamadı")

    technical = tokens[start:] if start is not None else []
    if read_media:
        from VideoBilgisi import technical_fields, source_type
        technical = technical_fields(path,source_type(path) or rip_source)

    try:
        resolved_title = (episode_title(show, season, episode, year=show_year, show_id=show_id) if show_id else episode_title(show, season, episode, year=show_year) if show_year else episode_title(show, season, episode)) if episode_name is None else episode_name
    except EpisodeLookupError:
        raise
    except Exception as exc:
        raise EpisodeLookupError("Bölüm adı çevrimiçi alınamadı: " + str(exc)) from exc
    title = safe_title(resolved_title)
    if not title:
        raise ValueError('Bölüm adı boş olamaz')

    # Kullanıcı seçimi otomatik kaynaktan önceliklidir.
    if override is not None:
        source = override.strip()

    output_show = re.sub(r'\s+\(?(?:19|20)\d{2}\)?$', '', show).strip()
    prefix = safe_title(output_show)
    parts = [prefix, f"S{season:02d}E{episode:02d}", title]
    parts.extend(technical)

    new_name = ".".join(parts)
    if source:
        source = re.sub(r'[<>:"/\\|?*]', "", source)
        new_name += "-" + source

    new_name += path.suffix

    return source, new_name

class Application:
    def __init__(self, root):
        self.root = root
        self.root.title("Dizi Adlandırıcı v1.1")
        self.root.geometry("1150x650")

        self.paths = {}
        self.proposals = {}
        self.results = queue.Queue()
        self.running = False

        ttk.Label(
            root, text="🎬 Dizi Adlandırıcı",
            font=("Segoe UI", 19, "bold")
        ).pack(pady=12)

        toolbar = ttk.Frame(root)
        toolbar.pack(fill="x", padx=12, pady=8)

        ttk.Button(
            toolbar, text="Dosya Ekle",
            command=self.add_files
        ).pack(side="left", padx=4)

        self.analyze_button = ttk.Button(
            toolbar, text="Analiz Et",
            command=self.start_analysis
        )
        self.analyze_button.pack(side="left", padx=4)

        ttk.Button(
            toolbar, text="Listeyi Temizle",
            command=self.clear
        ).pack(side="left", padx=4)

        columns = ("old", "new", "source", "status")
        self.table = ttk.Treeview(
            root, columns=columns,
            show="headings", selectmode="extended"
        )

        for key, label, width in [
            ("old", "Mevcut Dosya Adı", 365),
            ("new", "Yeni Dosya Adı", 435),
            ("source", "Kaynak", 100),
            ("status", "Durum", 160)
        ]:
            self.table.heading(key, text=label)
            self.table.column(key, width=width)

        self.table.pack(
            fill="both", expand=True, padx=12, pady=8
        )

        bottom = ttk.Frame(root)
        bottom.pack(fill="x", padx=12, pady=8)

        ttk.Label(
            bottom, text="Seçili dosyalar için kaynak:"
        ).pack(side="left", padx=5)

        self.source_entry = ttk.Entry(bottom, width=20)
        self.source_entry.pack(side="left", padx=5)

        ttk.Button(
            bottom, text="Kaynağı Değiştir",
            command=self.change_source
        ).pack(side="left", padx=5)

        ttk.Button(
            root, text="Seçilenleri Yeniden Adlandır",
            command=self.rename_selected
        ).pack(pady=10)

        self.root.after(100, self.poll_results)

    def add_files(self):
        files = filedialog.askopenfilenames(
            filetypes=[
                ("Videolar", "*.mkv *.mp4 *.avi *.m4v *.ts *.wmv")
            ]
        )
        for filename in files:
            path = Path(filename)
            if filename in self.paths.values():
                continue
            item = self.table.insert(
                "", "end",
                values=(path.name, "", "", "Bekliyor")
            )
            self.paths[item] = filename

    def clear(self):
        if self.running:
            return
        for item in self.table.get_children():
            self.table.delete(item)
        self.paths.clear()
        self.proposals.clear()

    def start_analysis(self):
        if self.running:
            return

        items = list(self.paths.items())
        if not items:
            messagebox.showinfo("Bilgi", "Önce dosya ekle.")
            return

        self.running = True
        self.analyze_button.configure(state="disabled")

        def worker():
            for item, filename in items:
                try:
                    source, new_name = analyze(Path(filename))
                    self.results.put(
                        (item, filename, source, new_name, None)
                    )
                except Exception as exc:
                    self.results.put(
                        (item, filename, "", "", str(exc))
                    )
            self.results.put(("DONE",))

        threading.Thread(target=worker, daemon=True).start()

    def poll_results(self):
        try:
            while True:
                result = self.results.get_nowait()

                if result[0] == "DONE":
                    self.running = False
                    self.analyze_button.configure(state="normal")
                    continue

                item, filename, source, new_name, error = result

                if not self.table.exists(item):
                    continue

                self.proposals.pop(item, None)

                if error:
                    self.table.item(
                        item, values=(
                            Path(filename).name, "", "", error
                        )
                    )
                    continue

                target = Path(filename).with_name(new_name)

                if target == Path(filename):
                    status = "Zaten doğru"
                elif target.exists():
                    status = "Hedef mevcut!"
                else:
                    status = "Hazır"

                self.table.item(
                    item, values=(
                        Path(filename).name,
                        new_name, source, status
                    )
                )
                self.proposals[item] = target

        except queue.Empty:
            pass

        self.root.after(100, self.poll_results)

    def change_source(self):
        if self.running:
            return

        source = self.source_entry.get().strip()
        if not source or re.search(r'[<>:"/\\|?*]', source):
            messagebox.showwarning(
                "Kaynak", "Geçerli bir kaynak adı yaz."
            )
            return

        for item in self.table.selection():
            if item not in self.proposals:
                continue

            current = self.proposals[item]
            values = list(self.table.item(item, "values"))
            old_source = values[2]

            stem = current.stem
            if old_source and stem.endswith("-" + old_source):
                stem = stem[:-(len(old_source) + 1)]

            target = current.with_name(
                stem + "-" + source + current.suffix
            )

            values[1] = target.name
            values[2] = source
            values[3] = (
                "Hedef mevcut!" if target.exists()
                else "Hazır"
            )

            self.table.item(item, values=values)
            self.proposals[item] = target

    def rename_selected(self):
        if self.running:
            return

        selected = [
            item for item in self.table.selection()
            if item in self.proposals
        ]

        if not selected:
            messagebox.showinfo(
                "Bilgi", "Önce analiz edilmiş dosyaları seç."
            )
            return

        if not messagebox.askyesno(
            "Onay", f"{len(selected)} dosya kontrol edilip "
                    "uygun olanlar yeniden adlandırılsın mı?"
        ):
            return

        targets = [
            str(self.proposals[item]).casefold()
            for item in selected
            if Path(self.paths[item]) != self.proposals[item]
        ]

        duplicates = {
            name for name in targets if targets.count(name) > 1
        }

        for item in selected:
            original = Path(self.paths[item])
            target = self.proposals[item]
            values = list(self.table.item(item, "values"))

            try:
                if not original.exists():
                    raise ValueError("Orijinal dosya bulunamadı")
                if original == target:
                    values[3] = "Zaten doğru"
                elif str(target).casefold() in duplicates:
                    values[3] = "Çakışma: atlandı"
                elif target.exists():
                    values[3] = "Hedef mevcut!"
                else:
                    original.rename(target)
                    values[3] = "Tamamlandı"
                    self.paths[item] = str(target)
                    values[0] = target.name
                    self.proposals[item] = target
            except Exception as exc:
                values[3] = f"Hata: {exc}"

            self.table.item(item, values=values)

if __name__ == "__main__":
    window = tk.Tk()
    Application(window)
    window.mainloop()
