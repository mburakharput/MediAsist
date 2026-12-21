import { FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { MkvInput } from "./services/native";
import { Download, FilePlus2, Film, FolderOpen, Layers, Scissors, Settings2, Subtitles, Trash2 } from "lucide-react";
import NativeDrop from "./NativeDrop";
import {
  analyzeDroppedMkv,
  analyzeReleaseMkv,
  applyReleaseMkvRemux,
  clipReleaseMkvVideo,
  extractReleaseMkvTrack,
  extractReleaseMkvTracks,
  extractMkvSubtitleForStudio,
  stageMkvEmbedSrtPath,
  mergeReleaseMkvTracks,
  openNamingItemInMkv,
  openReleaseMkvFolder,
  selectReleaseFfmpegTools,
  selectReleaseMkvEmbedSrt,
  matchFolderSubtitlesForMkv,
  selectReleaseMkvTools,
  syncReleaseMkvTitle,
  type MediaTrack,
  type ReleaseMkvAnalysisDto,
} from "./services/native";

interface EditableFileState {
  fileId: number;
  name: string;
  durationSeconds: number | null;
  fileSizeBytes?: number | null;
  tracks: MediaTrack[];
  keptAudioIds: number[];
  keptSubtitleIds: number[];
  defaultAudioId?: number;
  defaultSubtitleId?: number;
  trackNames: Record<number, string>;
  trackLanguages: Record<number, string>;
  stagedSrtName?: string;
  stagedSrtLanguage?: string;
  stagedSrtTitle?: string;
  subtitlePlanDefaultId?: number;
  subtitlePlanKeptIds?: number[];
}

const TURKISH_LANG_LABELS: Record<string, string> = {
  tr: "Türkçe", tur: "Türkçe",
  en: "İngilizce", eng: "İngilizce",
  de: "Almanca", deu: "Almanca", ger: "Almanca",
  fr: "Fransızca", fra: "Fransızca", fre: "Fransızca",
  es: "İspanyolca", spa: "İspanyolca",
  it: "İtalyanca", ita: "İtalyanca",
  pt: "Portekizce", por: "Portekizce",
  ru: "Rusça", rus: "Rusça",
  ar: "Arapça", ara: "Arapça",
  ja: "Japonca", jpn: "Japonca",
  ko: "Korece", kor: "Korece",
  hi: "Hintçe", hin: "Hintçe",
  zh: "Çince", zho: "Çince", chi: "Çince", cmn: "Çince",
  yue: "Kantonca",
  fa: "Farsça", fas: "Farsça", per: "Farsça",
  nl: "Felemenkçe", nld: "Felemenkçe", dut: "Felemenkçe",
  pl: "Lehçe", pol: "Lehçe",
  sv: "İsveççe", swe: "İsveççe",
  no: "Norveççe", nor: "Norveççe", nb: "Norveççe", nob: "Norveççe", nn: "Norveççe", nno: "Norveççe",
  da: "Danca", dan: "Danca",
  fi: "Fince", fin: "Fince",
  cs: "Çekçe", ces: "Çekçe", cze: "Çekçe",
  sk: "Slovakça", slk: "Slovakça", slo: "Slovakça",
  hu: "Macarca", hun: "Macarca",
  el: "Yunanca", ell: "Yunanca", gre: "Yunanca",
  ro: "Rumence", ron: "Rumence", rum: "Rumence",
  bg: "Bulgarca", bul: "Bulgarca",
  uk: "Ukraynaca", ukr: "Ukraynaca",
  sr: "Sırpça", srp: "Sırpça", scc: "Sırpça",
  hr: "Hırvatça", hrv: "Hırvatça", scr: "Hırvatça",
  bs: "Boşnakça", bos: "Boşnakça",
  sl: "Slovence", slv: "Slovence",
  he: "İbranice", heb: "İbranice",
  id: "Endonezce", ind: "Endonezce",
  ms: "Malayca", msa: "Malayca", may: "Malayca",
  th: "Tayca", tha: "Tayca",
  vi: "Vietnamca", vie: "Vietnamca",
  ta: "Tamilce", tam: "Tamilce",
  te: "Teluguca", tel: "Teluguca",
  bn: "Bengalce", ben: "Bengalce",
  ur: "Urduca", urd: "Urduca",
  az: "Azerbaycan Türkçesi", aze: "Azerbaycan Türkçesi",
  ka: "Gürcüce", kat: "Gürcüce", geo: "Gürcüce",
  hy: "Ermenice", hye: "Ermenice", arm: "Ermenice",
  et: "Estonca", est: "Estonca",
  lv: "Letonca", lav: "Letonca",
  lt: "Litvanca", lit: "Litvanca",
  is: "İzlandaca", isl: "İzlandaca", ice: "İzlandaca",
  mk: "Makedonca", mkd: "Makedonca", mac: "Makedonca",
  sq: "Arnavutça", sqi: "Arnavutça", alb: "Arnavutça",
  be: "Belarusça", bel: "Belarusça",
  ca: "Katalanca", cat: "Katalanca",
  eu: "Baskça", eus: "Baskça", baq: "Baskça",
  gl: "Galiçyaca", glg: "Galiçyaca",
  fil: "Filipince", tl: "Filipince", tgl: "Filipince",
  mt: "Maltaca", mlt: "Maltaca",
  ga: "İrlandaca", gle: "İrlandaca",
  cy: "Galce", cym: "Galce", wel: "Galce",
  af: "Afrikaans", afr: "Afrikaans",
  sw: "Svahili", swa: "Svahili",
  kk: "Kazakça", kaz: "Kazakça",
  uz: "Özbekçe", uzb: "Özbekçe",
  ky: "Kırgızca", kir: "Kırgızca",
  tk: "Türkmence", tuk: "Türkmence",
  ku: "Kürtçe", kur: "Kürtçe",
  mn: "Moğolca", mon: "Moğolca",
  ne: "Nepalce", nep: "Nepalce",
  si: "Seylanca", sin: "Seylanca",
  mr: "Marathi", mar: "Marathi",
  gu: "Gucaratça", guj: "Gucaratça",
  kn: "Kannadaca", kan: "Kannadaca",
  ml: "Malayalam", mal: "Malayalam",
  pa: "Pencapça", pan: "Pencapça",
  km: "Kmerce", khm: "Kmerce",
  my: "Birmanca", mya: "Birmanca", bur: "Birmanca",
  am: "Amharca", amh: "Amharca",
  la: "Latince", lat: "Latince",
  eo: "Esperanto", epo: "Esperanto",
};

const EDITORIAL_TITLE_MARKERS = [
  "commentary",
  "director",
  "yorum",
  "dublaj",
  "audio description",
  "descriptive",
  "signs",
  "songs",
  "karaoke",
  "lyrics",
  "cast",
  "crew",
  "isolated",
  "score",
  "music",
];

const PROMO_VIDEO_MARKERS = [
  "galaxytv",
  "small excellence",
  "torrentgalaxy",
  "rarbg",
  "yify",
  "yts",
  "tgx",
  "pahe",
  "psa",
  "ettv",
  "eztv",
  "etrg",
  "megusta",
  "encoded by",
  "ripped by",
  "www.",
  ".com",
  ".org",
  ".net",
  ".to",
  "http://",
  "https://",
];

function previewNormalizedTitle(kind: string, lang?: string, currentName?: string): string | undefined {
  const trimmed = (currentName ?? "").trim();
  const lower = trimmed.toLowerCase();
  if (kind === "video") {
    if (trimmed && PROMO_VIDEO_MARKERS.some((m) => lower.includes(m))) {
      return "(temizlenecek)";
    }
    return undefined;
  }
  if (kind !== "audio" && kind !== "subtitles" && kind !== "subtitle") return undefined;
  const label = TURKISH_LANG_LABELS[(lang ?? "").trim().toLowerCase()];
  if (!label) return undefined;
  if (!trimmed) return label;
  if (EDITORIAL_TITLE_MARKERS.some((m) => lower.includes(m))) return undefined;
  const tokens = lower.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  let isForced = false;
  let isSdh = false;
  for (const t of tokens) {
    if (t === "forced" || t === "zorunlu") isForced = true;
    else if (t === "sdh" || t === "hi" || t === "cc") isSdh = true;
  }
  const next = isForced ? `${label} (Forced)` : isSdh ? `${label} (SDH)` : label;
  return trimmed === next ? undefined : next;
}

function duration(seconds: number | null) {
  if (seconds === null || seconds === undefined) return "—";
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map((part) => String(part).padStart(2, "0"))
    .join(":");
}

function toEditableFile(raw: ReleaseMkvAnalysisDto, fallbackId: number): EditableFileState {
  const audioTracks = raw.tracks.filter((t) => t.kind === "audio");
  const subTracks = raw.tracks.filter((t) => t.kind === "subtitles" || t.kind === "subtitle");
  const trackNames: Record<number, string> = {};
  const trackLanguages: Record<number, string> = {};
  for (const t of raw.tracks) {
    if (t.name) trackNames[t.id] = t.name;
    if (t.language) trackLanguages[t.id] = t.language;
  }
  return {
    fileId: raw.fileId ?? fallbackId,
    name: raw.name,
    durationSeconds: raw.durationSeconds,
    fileSizeBytes: raw.fileSizeBytes,
    tracks: raw.tracks,
    keptAudioIds: audioTracks.map((t) => t.id),
    keptSubtitleIds: subTracks.map((t) => t.id),
    defaultAudioId: audioTracks.find((t) => t.isDefault)?.id ?? audioTracks[0]?.id,
    defaultSubtitleId: subTracks.find((t) => t.isDefault)?.id,
    trackNames,
    trackLanguages,
    subtitlePlanDefaultId: raw.subtitlePlan?.defaultId,
    subtitlePlanKeptIds: raw.subtitlePlan?.kept.map((t) => t.id),
    stagedSrtName: raw.stagedSrtName,
    stagedSrtLanguage: raw.stagedSrtLanguage ?? (raw.stagedSrtName ? "und" : undefined),
    stagedSrtTitle: undefined,
  };
}

function formatFileSize(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return "—";
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
  if (bytes >= 1024 ** 2) return `${Math.round(bytes / 1024 ** 2)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function shortVideoCodec(codec?: string): string {
  if (!codec) return "—";
  const up = codec.toUpperCase();
  if (up.includes("HEVC") || up.includes("H.265") || up.includes("MPEGH")) return "HEVC";
  if (up.includes("AVC") || up.includes("H.264")) return "H.264";
  if (up.includes("AV1")) return "AV1";
  if (up.includes("VP9")) return "VP9";
  return codec;
}

function exportFormatsForKind(kind: string): string[] {
  if (kind === "audio") return ["MP3", "AAC / M4A", "WAV", "FLAC", "Opus", "AC3", "Özgün ses"];
  if (kind === "video") return ["MKV", "MP4", "AVI", "MPEG"];
  return ["SRT", "ASS", "WebVTT", "Özgün altyazı"];
}

export default function ReleaseMkv({
  active = true,
  defaultKeepBackup = false,
  handoffRequest,
  onOpenSubtitleInStudio,
  embedReturnRequest,
}: {
  active?: boolean;
  defaultKeepBackup?: boolean;
  handoffRequest?: { seq: number; source: string };
  onOpenSubtitleInStudio?: (payload: { dropId: number; path: string; mkvFileId: number; mkvFileName: string }) => void;
  embedReturnRequest?: { seq: number; fileId: number; path: string };
}) {
  const [files, setFiles] = useState<EditableFileState[]>([]);
  const [checkedFileIds, setCheckedFileIds] = useState<number[]>([]);
  const [remuxScope, setRemuxScope] = useState<"current" | "batch">("current");
  const [selected, setSelected] = useState(0);
  const [trackIndex, setTrackIndex] = useState(0);
  const [busy, setBusy] = useState(false);
  const [filesHeightPx, setFilesHeightPx] = useState<number | null>(null);
  const [tracksColPct, setTracksColPct] = useState<number | null>(null);
  const filesScrollRef = useRef<HTMLDivElement>(null);
  const twoColRef = useRef<HTMLDivElement>(null);

  function startFilesResize(event: React.PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    event.preventDefault();
    const startY = event.clientY;
    const startH = filesScrollRef.current?.getBoundingClientRect().height ?? 180;
    const onMove = (ev: PointerEvent) => {
      const next = Math.max(88, Math.min(520, Math.round(startH + (ev.clientY - startY))));
      setFilesHeightPx(next);
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  }

  function startColumnsResize(event: React.PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    event.preventDefault();
    const box = twoColRef.current?.getBoundingClientRect();
    if (!box || box.width <= 0) return;
    const onMove = (ev: PointerEvent) => {
      const pct = ((ev.clientX - box.left) / box.width) * 100;
      setTracksColPct(Math.max(35, Math.min(76, Math.round(pct * 10) / 10)));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  }
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [keepBackup, setKeepBackup] = useState(defaultKeepBackup);
  const lastHandoffSeqRef = useRef<number>(0);

  useEffect(() => {
    setKeepBackup(defaultKeepBackup);
  }, [defaultKeepBackup]);

  useEffect(() => {
    if (!handoffRequest || handoffRequest.seq === lastHandoffSeqRef.current) return;
    lastHandoffSeqRef.current = handoffRequest.seq;
    setBusy(true);
    setError("");
    setStatus(`MKV dosyası aktarılıyor: ${handoffRequest.source}…`);
    void openNamingItemInMkv(handoffRequest.source)
      .then((results) => {
        const next = results.map(toEditableFile);
        setFiles(next);
        setSelected(0);
        setTrackIndex(0);
        setConfirmRemux(false);
        setStatus(`${next[0]?.name ?? handoffRequest.source} İsimlendirme’den MKV Merkezi’ne aktarıldı.`);
      })
      .catch((cause) => handleCause(cause))
      .finally(() => setBusy(false));
  }, [handoffRequest]);
  const lastEmbedReturnSeqRef = useRef(0);
  useEffect(() => {
    if (!embedReturnRequest || embedReturnRequest.seq === lastEmbedReturnSeqRef.current) return;
    lastEmbedReturnSeqRef.current = embedReturnRequest.seq;
    setBusy(true);
    setError("");
    stageMkvEmbedSrtPath(embedReturnRequest.fileId, embedReturnRequest.path)
      .then((staged) => {
        setFiles((prev) =>
          prev.map((cur) =>
            cur.fileId === embedReturnRequest.fileId
              ? {
                  ...cur,
                  stagedSrtName: staged.fileName,
                  stagedSrtLanguage: staged.language ?? "tur",
                  stagedSrtTitle: undefined,
                }
              : cur,
          ),
        );
        const idx = files.findIndex((f) => f.fileId === embedReturnRequest.fileId);
        if (idx >= 0) setSelected(idx);
        setStatus(`Altyazı Stüdyosu'ndan düzenlenen SRT gömülmeye hazır: ${staged.fileName}. Remux uygula ile MKV'ye gömebilirsiniz.`);
      })
      .catch((cause) => handleCause(cause))
      .finally(() => setBusy(false));
  }, [embedReturnRequest]);

  async function handleOpenSubtitleInStudio() {
    if (!file || !track || busy || !onOpenSubtitleInStudio) return;
    setBusy(true);
    setError("");
    setStatus("Altyazı parçası çıkarılıp Altyazı Stüdyosu'na aktarılıyor…");
    try {
      const extracted = await extractMkvSubtitleForStudio(file.fileId, track.id);
      onOpenSubtitleInStudio({
        dropId: extracted.dropId,
        path: extracted.path,
        mkvFileId: file.fileId,
        mkvFileName: file.name,
      });
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  const [normalizeAudio, setNormalizeAudio] = useState(true);
  const [confirmRemux, setConfirmRemux] = useState(false);
  const [mkvTab, setMkvTab] = useState<"tracks" | "clip">("tracks");
  const [trackFilter, setTrackFilter] = useState<"all" | "kept" | "subtitles">("all");
  const [exportIds, setExportIds] = useState<number[]>([]);
  const [formats, setFormats] = useState<Record<string, string>>({});
  const [mergeBasket, setMergeBasket] = useState<Array<{ fileId: number; fileName: string; trackId: number; label: string }>>([]);

  const file = files[selected];
  const track = file?.tracks[trackIndex];
  useEffect(() => { setExportIds([]); }, [file?.fileId, file?.tracks]);
  const marked = file?.tracks.filter(t => exportIds.includes(t.id)) ?? [];
  const exporting = marked.length ? marked : track ? [track] : [];
  const formatKey = (kind: string) => kind === "subtitles" ? "subtitle" : kind;
  const exportKinds = [...new Set(exporting.map(t => formatKey(t.kind)))];
  const checkedFileCount = checkedFileIds.filter(id => files.some(f => f.fileId === id)).length;
  const chosenFormat = (kind: string) => formats[formatKey(kind)] ?? exportFormatsForKind(kind)[0];

  function handleCause(cause: unknown) {
    if (typeof cause === "object" && cause !== null && "code" in cause && cause.code === "cancelled") {
      setStatus("İşlem iptal edildi; kaynak dosya korundu.");
      return;
    }
    const msg =
      typeof cause === "object" && cause !== null && "message" in cause
        ? String((cause as { message: unknown }).message)
        : "MKV işlemi başarısız.";
    if (/iptal edildi/i.test(msg)) {
      setError("");
      setStatus(msg);
      return;
    }
    setStatus("");
    setError(msg);
  }

  function updateCurrentFile(updater: (cur: EditableFileState) => EditableFileState) {
    setFiles((prev) => prev.map((item, idx) => (idx === selected ? updater(item) : item)));
  }

  async function handleSelectMkvTools() {
    setBusy(true);
    setError("");
    setStatus("MKVToolNix doğrulanıyor…");
    try {
      await selectReleaseMkvTools();
      setStatus("MKVToolNix doğrulandı.");
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  async function handleSelectFfmpegTools() {
    setBusy(true);
    setError("");
    setStatus("FFmpeg ve FFprobe doğrulanıyor…");
    try {
      await selectReleaseFfmpegTools();
      setStatus("FFmpeg ve FFprobe doğrulandı.");
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  async function handleAnalyzeFiles(source: MkvInput = "files") {
    setBusy(true);
    setError("");
    setStatus(
      source === "zip" ? "ZIP arşivi açılıyor ve MKV dosyaları analiz ediliyor…" :
      source === "rar" ? "RAR arşivi açılıyor ve MKV dosyaları analiz ediliyor…" :
      source === "folder" ? "Klasördeki MKV dosyaları analiz ediliyor…" :
      "MKV dosyaları analiz ediliyor…",
    );
    try {
      const analyzed = await analyzeReleaseMkv(source);
      const mapped = analyzed.map((item, idx) => toEditableFile(item, files.length + idx + 1));
      setSelected(files.length);
      setTrackIndex(0);
      setFiles([...files, ...mapped]);
      setConfirmRemux(false);
      setStatus(`${mapped.length} MKV dosyası analiz edildi.`);
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  async function handleEmbedSrt(sameName = false) {
    if (!file) return;
    const validChecked = checkedFileIds.filter((id) => files.some((f) => f.fileId === id));
    if (sameName && validChecked.length > 1) {
      setBusy(true);
      setError("");
      let matched = 0;
      const updates = new Map<number, { name: string; lang: string }>();
      try {
        for (let i = 0; i < validChecked.length; i += 1) {
          const target = files.find((f) => f.fileId === validChecked[i]);
          if (!target) continue;
          setStatus(`Aynı adlı SRT aranıyor (${i + 1}/${validChecked.length}): ${target.name}…`);
          try {
            const staged = await selectReleaseMkvEmbedSrt(target.fileId, true);
            updates.set(target.fileId, {
              name: staged.fileName,
              lang: staged.language ?? "und",
            });
            matched += 1;
          } catch {
            // Skip files without a matching sidecar SRT
          }
        }
        if (updates.size > 0) {
          setFiles((prev) =>
            prev.map((cur) => {
              const found = updates.get(cur.fileId);
              if (!found) return cur;
              return {
                ...cur,
                stagedSrtName: found.name,
                stagedSrtLanguage: found.lang,
                stagedSrtTitle: undefined,
              };
            }),
          );
        }
        setStatus(`Seçili ${validChecked.length} dosyadan ${matched} tanesine aynı adlı SRT eklendi.`);
      } finally {
        setBusy(false);
      }
      return;
    }

    setBusy(true);
    setError("");
    setStatus("Harici altyazı dosyası okunuyor…");
    try {
      const targetIds = validChecked.length > 0 ? validChecked : files.map((f) => f.fileId);
      const staged = await selectReleaseMkvEmbedSrt(
        file.fileId,
        sameName,
        !sameName && targetIds.length > 1 ? targetIds : undefined,
      );
      if (staged.matchedItems && staged.matchedItems.length > 1) {
        const byId = new Map(staged.matchedItems.map((m) => [m.fileId, m]));
        setFiles((prev) =>
          prev.map((cur) => {
            const found = byId.get(cur.fileId);
            if (!found) return cur;
            return {
              ...cur,
              stagedSrtName: found.fileName,
              stagedSrtLanguage: found.language ?? "und",
              stagedSrtTitle: undefined,
            };
          }),
        );
        setStatus(`Arşivden ${staged.matchedItems.length}/${targetIds.length} MKV dosyası için eşleşen SRT otomatik hazırlandı.`);
      } else {
        const detectedLang = staged.language ?? "und";
        updateCurrentFile((cur) => ({
          ...cur,
          stagedSrtName: staged.fileName,
          stagedSrtLanguage: detectedLang,
          stagedSrtTitle: undefined,
        }));
        setStatus(`Gömülecek harici SRT hazırlandı: ${staged.fileName} (${detectedLang})`);
      }
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  async function handleMatchFolderSubtitles() {
    if (!file || busy) return;
    setBusy(true);
    setError("");
    setStatus("Klasördeki .srt dosyaları SxxExx koduna göre eşleştiriliyor…");
    try {
      const validChecked = checkedFileIds.filter((id) => files.some((f) => f.fileId === id));
      const targetIds = validChecked.length > 0 ? validChecked : files.map((f) => f.fileId);
      const staged = await matchFolderSubtitlesForMkv(file.fileId, targetIds);
      const items = staged.matchedItems && staged.matchedItems.length > 0
        ? staged.matchedItems
        : [{ fileId: file.fileId, fileName: staged.fileName, sha256: staged.sha256, language: staged.language }];
      const byId = new Map(items.map((m) => [m.fileId, m]));
      setFiles((prev) =>
        prev.map((cur) => {
          const found = byId.get(cur.fileId);
          if (!found) return cur;
          return {
            ...cur,
            stagedSrtName: found.fileName,
            stagedSrtLanguage: found.language ?? "tur",
            stagedSrtTitle: undefined,
          };
        }),
      );
      setStatus(`Klasörden ${items.length}/${targetIds.length} MKV dosyası için eşleşen SRT otomatik hazırlandı. Uygulamak için toplu remux başlatın.`);
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  type MkvRemuxTemplate = {
    id: string;
    name: string;
    audioLangs: string[]; // empty = keep first/all
    keepOnlyFirstAudio?: boolean;
    subLangs: string[];
    excludeSdh: boolean;
    defaultSubLang?: string;
  };
  const MKV_TEMPLATE_KEY = "mediasist.mkv.remux_templates.v1";
  const [customTemplates, setCustomTemplates] = useState<MkvRemuxTemplate[]>(() => {
    try {
      const raw = localStorage.getItem(MKV_TEMPLATE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  });

  function applyRemuxTemplate(tpl: MkvRemuxTemplate) {
    if (!file) return;
    const normLang = (lang?: string) => (lang ?? "").trim().toLowerCase().slice(0, 2);
    const isSdh = (name?: string) => /\b(sdh|cc|hi|hearing[\s_-]*impaired|closed[\s_-]*captions?)\b/i.test(name ?? "");
    const applyToEntry = (cur: EditableFileState): EditableFileState => {
      const allAudio = cur.tracks.filter((t) => t.kind === "audio");
      const allSubs = cur.tracks.filter((t) => t.kind === "subtitles" || t.kind === "subtitle");
      let keptAudio = allAudio;
      if (tpl.keepOnlyFirstAudio) {
        keptAudio = allAudio.slice(0, 1);
      } else if (tpl.audioLangs.length > 0) {
        const filtered = allAudio.filter((t) => tpl.audioLangs.includes(normLang(t.language)));
        keptAudio = filtered.length > 0 ? filtered : allAudio.slice(0, 1);
      }
      const keptSubs = allSubs.filter((t) => {
        if (tpl.excludeSdh && isSdh(t.name)) return false;
        if (tpl.subLangs.length === 0) return true;
        return tpl.subLangs.includes(normLang(t.language));
      });
      const defaultSub = (tpl.defaultSubLang
        ? keptSubs.find((t) => normLang(t.language) === tpl.defaultSubLang)
        : undefined) ?? keptSubs[0];
      return {
        ...cur,
        keptAudioIds: keptAudio.map((t) => t.id),
        defaultAudioId: keptAudio[0]?.id,
        keptSubtitleIds: keptSubs.map((t) => t.id),
        defaultSubtitleId: defaultSub?.id,
      };
    };
    const validChecked = checkedFileIds.filter((id) => files.some((f) => f.fileId === id));
    const targetCount = validChecked.length > 0 ? validChecked.length : files.length;
    setFiles((prev) =>
      prev.map((cur) => (validChecked.length === 0 || validChecked.includes(cur.fileId) ? applyToEntry(cur) : cur)),
    );
    setConfirmRemux(false);
    setStatus(`“${tpl.name}” şablonu ${targetCount} dosyaya uygulandı. Kaydetmek için remux başlatın.`);
  }

  function saveCurrentAsTemplate() {
    if (!file) return;
    const normLang = (lang?: string) => (lang ?? "").trim().toLowerCase().slice(0, 2);
    const keptAudioLangs = Array.from(
      new Set(file.tracks.filter((t) => t.kind === "audio" && file.keptAudioIds.includes(t.id)).map((t) => normLang(t.language)).filter(Boolean)),
    );
    const keptSubLangs = Array.from(
      new Set(file.tracks.filter((t) => (t.kind === "subtitles" || t.kind === "subtitle") && file.keptSubtitleIds.includes(t.id)).map((t) => normLang(t.language)).filter(Boolean)),
    );
    const defSub = file.tracks.find((t) => t.id === file.defaultSubtitleId);
    const label = [
      keptAudioLangs.length ? `Ses: ${keptAudioLangs.join("/").toUpperCase()}` : "Ses: Tümü",
      keptSubLangs.length ? `Alt: ${keptSubLangs.join("/").toUpperCase()}` : "Alt: Yok",
    ].join(" · ");
    const nextTpl: MkvRemuxTemplate = {
      id: `tpl-${Date.now()}`,
      name: label,
      audioLangs: keptAudioLangs,
      subLangs: keptSubLangs,
      excludeSdh: true,
      defaultSubLang: defSub ? normLang(defSub.language) : undefined,
    };
    const next = [...customTemplates.filter((t) => t.name !== label), nextTpl];
    setCustomTemplates(next);
    try { localStorage.setItem(MKV_TEMPLATE_KEY, JSON.stringify(next)); } catch { /* ignore */ }
    setStatus(`Remux şablonu kaydedildi: ${label}`);
  }

  function handleKeepOnlyTrEnNoSdh() {
    if (!file) return;
    const isTr = (lang?: string) => {
      const norm = (lang ?? "").trim().toLowerCase();
      return norm === "tur" || norm === "tr" || norm.startsWith("tr-") || norm.startsWith("tur-");
    };
    const isEn = (lang?: string) => {
      const norm = (lang ?? "").trim().toLowerCase();
      return norm === "eng" || norm === "en" || norm.startsWith("en-") || norm.startsWith("eng-");
    };
    const isSdh = (name?: string) =>
      /\b(sdh|cc|hi|hearing[\s_-]*impaired|closed[\s_-]*captions?)\b/i.test(name ?? "");

    const applyFilterToEntry = (cur: EditableFileState): EditableFileState => {
      const allSubs = cur.tracks.filter((t) => t.kind === "subtitles" || t.kind === "subtitle");
      const kept = allSubs.filter((t) => (isTr(t.language) || isEn(t.language)) && !isSdh(t.name));
      const defaultSub = kept.find((t) => isTr(t.language)) ?? kept[0];
      return {
        ...cur,
        keptSubtitleIds: kept.map((t) => t.id),
        defaultSubtitleId: defaultSub?.id,
      };
    };

    const validChecked = checkedFileIds.filter((id) => files.some((f) => f.fileId === id));
    if (validChecked.length > 0) {
      setFiles((prev) => prev.map((cur) => (validChecked.includes(cur.fileId) ? applyFilterToEntry(cur) : cur)));
      setConfirmRemux(false);
      setStatus(`Seçili ${validChecked.length} dosya için yalnızca SDH olmayan TR/EN altyazılar seçildi.`);
      return;
    }

    const allSubs = file.tracks.filter((t) => t.kind === "subtitles" || t.kind === "subtitle");
    const nextFile = applyFilterToEntry(file);
    updateCurrentFile(() => nextFile);
    setConfirmRemux(false);
    setStatus(
      `Yalnızca SDH olmayan TR/EN altyazılar seçildi (${nextFile.keptSubtitleIds.length} korunacak, ${allSubs.length - nextFile.keptSubtitleIds.length} kaldırılacak).`,
    );
  }

  async function remuxSingleEntry(target: EditableFileState) {
    const keptSubtitles = target.tracks
      .filter((t) => (t.kind === "subtitles" || t.kind === "subtitle") && target.keptSubtitleIds.includes(t.id))
      .map((t) => ({
        ...t,
        language: target.trackLanguages[t.id] ?? t.language,
        name: target.trackNames[t.id] ?? t.name,
        isDefault: target.defaultSubtitleId === t.id,
      }));
    const safeDefaultSubId =
      target.defaultSubtitleId !== undefined && target.keptSubtitleIds.includes(target.defaultSubtitleId)
        ? target.defaultSubtitleId
        : undefined;
    const outcome = await applyReleaseMkvRemux(
      target.fileId,
      {
        keptSubtitles,
        defaultSubtitleId: safeDefaultSubId,
        defaultAudioId: target.defaultAudioId,
        audioKept: target.keptAudioIds,
        trackNames: target.trackNames,
        trackLanguages: target.trackLanguages,
        embedStagedSrt: Boolean(target.stagedSrtName),
        stagedSrtLanguage: target.stagedSrtName ? (target.stagedSrtLanguage || "und") : undefined,
        stagedSrtTitle: target.stagedSrtName ? (target.stagedSrtTitle?.trim() || undefined) : undefined,
        normalizeAudioNames: normalizeAudio,
        keepBackup,
      },
      true,
    );
    const refreshed = toEditableFile(
      {
        fileId: target.fileId,
        name: target.name,
        durationSeconds: target.durationSeconds,
        tracks: outcome.updatedTracks,
      },
      target.fileId,
    );
    return { outcome, refreshed };
  }

  async function handleConfirmedRemux() {
    if (!file) return;
    setBusy(true);
    setError("");
    setStatus(`Remux uygulanıyor: ${file.name}…`);
    try {
      const { outcome, refreshed } = await remuxSingleEntry(file);
      setFiles((prev) => prev.map((item, idx) => (idx === selected ? refreshed : item)));
      setTrackIndex(0);
      setConfirmRemux(false);
      setStatus(
        `Remux tamamlandı: ${outcome.outputPath ?? outcome.result.target} (${outcome.result.verifiedAudio} ses, ${outcome.result.verifiedSubtitles} altyazı doğrulandı${outcome.result.backup ? " · .backup korundu" : ""}).`,
      );
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmedBatchRemux() {
    const validChecked = checkedFileIds.filter((id) => files.some((f) => f.fileId === id));
    const targets = validChecked.length > 0
      ? files.filter((f) => validChecked.includes(f.fileId))
      : files;
    if (targets.length === 0) return;
    setBusy(true);
    setError("");
    let okCount = 0;
    const failedNames: string[] = [];
    const outputFolders = new Set<string>();
    const refreshedById = new Map<number, EditableFileState>();
    try {
      for (let i = 0; i < targets.length; i += 1) {
        const target = targets[i];
        setStatus(`Toplu remux (${i + 1}/${targets.length}): ${target.name}…`);
        try {
          const { outcome, refreshed } = await remuxSingleEntry(target);
          if (outcome.outputPath) {
            outputFolders.add(outcome.outputPath.slice(0, outcome.outputPath.lastIndexOf("\\")));
          }
          refreshedById.set(target.fileId, refreshed);
          okCount += 1;
        } catch {
          failedNames.push(target.name);
        }
      }
      if (refreshedById.size > 0) {
        setFiles((prev) => prev.map((item) => refreshedById.get(item.fileId) ?? item));
      }
      setTrackIndex(0);
      setConfirmRemux(false);
      if (failedNames.length > 0) {
        setError(`Bazı dosyalar remuxlanamadı: ${failedNames.join(", ")}`);
      }
      setStatus(`Toplu remux tamamlandı: ${okCount}/${targets.length} dosya başarıyla yeniden paketlendi.${outputFolders.size ? ` Çıktı: ${Array.from(outputFolders).join(" · ")}` : ""}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleAnalyzeDropped(id: number) {
    setBusy(true);
    setError("");
    setStatus(files.length > 0 ? "Bırakılan kaynak taranıyor (MKV / harici altyazı)…" : "Bırakılan MKV dosyaları analiz ediliyor…");
    try {
      const existingIds = files.length > 0 ? files.map((f) => f.fileId) : undefined;
      const analyzed = await analyzeDroppedMkv(id, existingIds);
      if (files.length > 0 && analyzed.length > 0 && analyzed.every((item) => item.tracks.length === 0 && item.stagedSrtName)) {
        const byId = new Map(analyzed.map((item) => [item.fileId, item]));
        setFiles((prev) =>
          prev.map((cur) => {
            const found = byId.get(cur.fileId);
            if (!found || !found.stagedSrtName) return cur;
            return {
              ...cur,
              stagedSrtName: found.stagedSrtName,
              stagedSrtLanguage: found.stagedSrtLanguage ?? "und",
              stagedSrtTitle: undefined,
            };
          }),
        );
        setStatus(`Bırakılan kaynaktan ${analyzed.length} harici altyazı mevcut MKV bölümleriyle eşleştirildi.`);
        return;
      }
      const editable = analyzed.map((item, idx) => toEditableFile(item, idx + 1));
      setFiles(editable);
      setSelected(0);
      setTrackIndex(0);
      setConfirmRemux(false);
      setStatus(`${editable.length} MKV dosyası bırakılan kaynaktan analiz edildi.`);
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  async function handleSyncInternalTitle() {
    if (!file) return;
    setBusy(true);
    setError("");
    setStatus(`MKV iç başlığı dosya adıyla eşitleniyor: ${file.name}…`);
    try {
      const synced = await syncReleaseMkvTitle(file.fileId);
      setStatus(`MKV iç başlığı eşitlendi: "${synced.title}"`);
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  async function handleExtractTrack() {
    if (!file || !exporting.length || busy) return;
    setBusy(true);
    setError("");
    setStatus(`Parça dışa aktarılıyor: ${file.name} (#${exporting[0].id})…`);
    try {
      if (exporting.length > 1) {
        setStatus(`${exporting.length} parça dışa aktarılıyor…`);
        const batch = await extractReleaseMkvTracks(file.fileId, exporting.map(t => ({
          trackId: t.id, formatName: chosenFormat(t.kind),
        })));
        setExportIds(ids => ids.filter(id => !batch.completed.includes(id)));
        const summary = `${batch.completed.length}/${exporting.length} parça kaydedildi.`;
        const outcome = `${summary}${batch.completed.length ? ` Çıktı: ${batch.folder}` : ""}${batch.cancelled ? " İşlem iptal edildi." : ""}`;
        if (batch.errors.length) {
          setStatus("");
          setError(`${outcome} ${batch.errors.join(" ")}`);
        } else setStatus(outcome);
      } else {
        const selectedTrack = exporting[0];
        const out = await extractReleaseMkvTrack(file.fileId, selectedTrack.id, chosenFormat(selectedTrack.kind));
        setExportIds([]);
        setStatus(`Parça dışa aktarıldı: ${out.outputPath} (${out.bytes} bayt)`);
      }
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  async function handleClipSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    const data = new FormData(event.currentTarget);
    const startMs = Number(data.get("startMs"));
    const endMs = Number(data.get("endMs"));
    const formatName = String(data.get("clipFormat") ?? "MKV");
    setBusy(true);
    setError("");
    setStatus(`Video kesiti çıkarılıyor: ${file.name}…`);
    try {
      const out = await clipReleaseMkvVideo(file.fileId, startMs, endMs, formatName);
      setStatus(`Video kesiti kaydedildi: ${out.outputPath} (${out.bytes} bayt)`);
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  function handleAddToMergeBasket() {
    if (!file || !track) return;
    if (mergeBasket.some((m) => m.fileId === file.fileId && m.trackId === track.id)) return;
    setMergeBasket((prev) => [
      ...prev,
      {
        fileId: file.fileId,
        fileName: file.name,
        trackId: track.id,
        label: `${file.name} · #${track.id} (${track.kind})`,
      },
    ]);
    setStatus(`Birleştirme listesine eklendi: ${file.name} #${track.id}`);
  }

  async function handleMergeExecute() {
    if (mergeBasket.length === 0) return;
    setBusy(true);
    setError("");
    setStatus(`${mergeBasket.length} parça birleştiriliyor…`);
    try {
      const out = await mergeReleaseMkvTracks(
        mergeBasket.map(({ fileId, trackId }) => ({ fileId, trackId })),
      );
      setMergeBasket([]);
      setStatus(`Seçili parçalar birleştirildi: ${out.outputPath} (${out.bytes} bayt)`);
    } catch (cause) {
      handleCause(cause);
    } finally {
      setBusy(false);
    }
  }

  const isAudio = track?.kind === "audio";
  const isSub = track?.kind === "subtitles" || track?.kind === "subtitle";
  const isKept = track
    ? track.kind === "video"
      ? true
      : isAudio
        ? Boolean(file?.keptAudioIds.includes(track.id))
        : Boolean(file?.keptSubtitleIds.includes(track.id))
    : false;
  const isDefault = track
    ? track.kind === "video"
      ? track.isDefault
      : isAudio
        ? file?.defaultAudioId === track.id
        : file?.defaultSubtitleId === track.id
    : false;

  const totalSubCount = file
    ? file.tracks.filter((t) => t.kind === "subtitles" || t.kind === "subtitle").length
    : 0;
  const totalVideoCount = file ? file.tracks.filter((t) => t.kind === "video").length : 0;
  const keptCount = file
    ? totalVideoCount + file.keptAudioIds.length + file.keptSubtitleIds.length
    : 0;
  const removedSubCount = file ? Math.max(0, totalSubCount - file.keptSubtitleIds.length) : 0;
  const visibleTracks = file
    ? file.tracks
        .map((entry, index) => ({ entry, index }))
        .filter(({ entry }) => {
          if (trackFilter === "all") return true;
          const sub = entry.kind === "subtitles" || entry.kind === "subtitle";
          if (trackFilter === "subtitles") return sub;
          if (entry.kind === "video") return true;
          return entry.kind === "audio"
            ? file.keptAudioIds.includes(entry.id)
            : file.keptSubtitleIds.includes(entry.id);
        })
    : [];

  return (
    <div className="release-mkv" data-tracks={mkvTab === "tracks" && !!file}>
      <div className="mkv-top-bar">
        <nav className="archive-seg-tabs workspace-header-tabs" aria-label="MKV çalışma alanı">
          <button type="button" aria-pressed={mkvTab === "tracks"} className={mkvTab === "tracks" ? "is-active" : undefined} onClick={() => setMkvTab("tracks")}>
            <Layers size={13} aria-hidden="true" /> Parçalar &amp; Remux
          </button>
          <button type="button" aria-pressed={mkvTab === "clip"} className={mkvTab === "clip" ? "is-active" : undefined} onClick={() => setMkvTab("clip")}>
            <Scissors size={13} aria-hidden="true" /> Kesit &amp; Birleştirme
          </button>
        </nav>
        <div className="action-row">
          <button className="release-primary" type="button" disabled={busy} onClick={() => void handleAnalyzeFiles("files")}>
            <FilePlus2 size={14} aria-hidden="true" /> Dosya seç ve analiz et
          </button>
          {file && (
            <>
              <button
                type="button"
                disabled={busy}
                onClick={() => void openReleaseMkvFolder(file.fileId).catch((cause) => handleCause(cause))}
              >
                <FolderOpen size={15} /> Klasörü aç
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setFiles(files.filter((_, index) => index !== selected));
                  setSelected(Math.max(0, selected - 1));
                  setTrackIndex(0);
                  setConfirmRemux(false);
                }}
              >
                <Trash2 size={15} /> Listeden çıkar
              </button>
              <button
                type="button"
                disabled={busy}
                title="Eklenen MKV listesini temizler; dosyaları silmez."
                onClick={() => {
                  setFiles([]);
                  setCheckedFileIds([]);
                  setSelected(0);
                  setTrackIndex(0);
                  setMergeBasket([]);
                  setConfirmRemux(false);
                  setStatus("MKV çalışma listesi temizlendi.");
                }}
              >
                <Trash2 size={14} aria-hidden="true" /> Listeyi temizle
              </button>
            </>
          )}
          {files.length > 0 && <span className="mkv-count-pill">{files.length} dosya</span>}
          <details className="mkv-tools-menu">
            <summary><Settings2 size={13} aria-hidden="true" /> Araçlar ▾</summary>
            <div className="mkv-tools-popover">
              <button type="button" disabled={busy} onClick={() => void handleSelectMkvTools()}>
                <FolderOpen size={15} /> MKVToolNix klasörünü seç
              </button>
              <button type="button" disabled={busy} onClick={() => void handleSelectFfmpegTools()}>
                <FolderOpen size={15} /> FFmpeg klasörünü seç
              </button>
              <button type="button" disabled={busy} onClick={() => void handleAnalyzeFiles("zip")}>
                <FolderOpen size={15} /> ZIP arşivinden MKV aç
              </button>
              <button type="button" disabled={busy} onClick={() => void handleAnalyzeFiles("rar")}>
                <FolderOpen size={15} /> RAR arşivinden MKV aç
              </button>
            </div>
          </details>
        </div>
      </div>

      {error && <FeedbackNotice role="alert" className="status-error-banner">{error}</FeedbackNotice>}
      {!error && !busy && status && <FeedbackNotice role="status">{status}</FeedbackNotice>}
      {busy && <FeedbackNotice role="status" tone="progress">{status || "MKV işlemi devam ediyor…"}</FeedbackNotice>}

      {active && (
        <NativeDrop
          hint="MKV analizi için dosya, klasör, ZIP veya RAR bırakın."
          action="Bırakılan MKV kaynağını analiz et"
          disabled={busy}
          hidden={files.length > 0}
          onChoose={(drop) => void handleAnalyzeDropped(drop.id)}
        />
      )}

      <div className="release-data-panel">
        <div
          ref={filesScrollRef}
          className="mkv-files-scroll"
          style={filesHeightPx !== null ? { height: `${filesHeightPx}px`, maxHeight: `${filesHeightPx}px` } : undefined}
        >
        <table aria-label="Analiz edilen MKV dosyaları">
          <thead>
            <tr>
              {files.length > 1 && (
                <th className="mkv-col-tight mkv-col-center">
                  <input
                    type="checkbox"
                    aria-label="Tüm MKV dosyalarını seç"
                    checked={files.length > 0 && files.every((f) => checkedFileIds.includes(f.fileId))}
                    disabled={busy}
                    onChange={(e) =>
                      setCheckedFileIds(e.target.checked ? files.map((f) => f.fileId) : [])
                    }
                  />
                </th>
              )}
              <th>Dosya adı</th>
              <th className="mkv-col-tight">Süre</th>
              <th className="mkv-col-tight">Boyut</th>
              <th className="mkv-col-tight">Video</th>
              <th className="mkv-col-tight mkv-col-center">Ses</th>
              <th className="mkv-col-tight mkv-col-center">Altyazı</th>
              <th className="mkv-col-tight">Durum</th>
            </tr>
          </thead>
          <tbody>
            {files.map((entry, index) => {
              const allSub = entry.tracks.filter(({ kind }) => kind === "subtitles" || kind === "subtitle").length;
              const keptSub = entry.keptSubtitleIds.length;
              const isChecked = checkedFileIds.includes(entry.fileId);
              return (
              <tr key={`${entry.fileId}-${index}`} data-selected={index === selected}>
                {files.length > 1 && (
                  <td className="mkv-col-tight mkv-col-center">
                    <input
                      type="checkbox"
                      aria-label={`Seç: ${entry.name}`}
                      checked={isChecked}
                      disabled={busy}
                      onChange={(e) =>
                        setCheckedFileIds((prev) =>
                          e.target.checked
                            ? [...prev.filter((id) => id !== entry.fileId), entry.fileId]
                            : prev.filter((id) => id !== entry.fileId),
                        )
                      }
                    />
                  </td>
                )}
                <td className="mkv-col-name">
                  <div className="mkv-file-stack">
                    <button
                      type="button"
                      title={entry.name}
                      onClick={() => {
                        setSelected(index);
                        setTrackIndex(0);
                        setConfirmRemux(false);
                      }}
                    >
                      <Film size={15} aria-hidden="true" /> <span className="mkv-file-name-clamp">{entry.name}</span>
                    </button>
                    {entry.stagedSrtName && (
                      <span className="mkv-file-sub" title={`Harici altyazı: ${entry.stagedSrtName}`}>
                        <Subtitles size={14} aria-hidden="true" /> {entry.stagedSrtName}
                      </span>
                    )}
                  </div>
                </td>
                <td className="mkv-col-tight mkv-col-num">{duration(entry.durationSeconds)}</td>
                <td className="mkv-col-tight mkv-col-num">{formatFileSize(entry.fileSizeBytes)}</td>
                <td className="mkv-col-tight" title={entry.tracks.find(({ kind }) => kind === "video")?.codec ?? undefined}>
                  {shortVideoCodec(entry.tracks.find(({ kind }) => kind === "video")?.codec)}
                </td>
                <td className="mkv-col-tight mkv-col-center">{entry.tracks.filter(({ kind }) => kind === "audio").length}</td>
                <td className="mkv-col-tight mkv-col-center">{keptSub !== allSub ? `${allSub} → ${keptSub}` : allSub}</td>
                <td className="mkv-col-tight mkv-col-status" title={entry.stagedSrtName ? `Harici SRT: ${entry.stagedSrtName}` : "Analiz tamamlandı"}>
                  {entry.stagedSrtName ? "Harici SRT hazır" : "Analiz tamamlandı"}
                </td>
              </tr>
              );
            })}
            {!files.length && (
              <tr>
                <td colSpan={7} className="operation-hint">Analiz edilen MKV dosyası yok.</td>
              </tr>
            )}
          </tbody>
        </table>
        </div>
      </div>

      {mkvTab === "tracks" && file && (
        <div
          className="mkv-row-splitter"
          role="separator"
          aria-orientation="horizontal"
          aria-label="Dosya ve parça alanlarını boyutlandır"
          title="Sürükleyerek yüksekliği ayarla · Sıfırlamak için çift tıkla"
          onPointerDown={startFilesResize}
          onDoubleClick={() => setFilesHeightPx(null)}
        />
      )}

      {mkvTab === "tracks" && (
      <div
        ref={twoColRef}
        className="mkv-two-col mkv-two-col-resizable"
        style={
          tracksColPct !== null
            ? { gridTemplateColumns: `minmax(0, ${tracksColPct}%) 10px minmax(240px, 1fr)` }
            : undefined
        }
      >
        <section className="release-data-panel mkv-tracks-card">
          <div className="mkv-card-head">
            <div className="mkv-card-head-row mkv-tracks-head-row">
              <h2 title={file?.name}>Parçalar{file && ` · ${file.name}`}</h2>
              {file && (
                <div className="mkv-filter-seg" role="tablist" aria-label="Parça filtresi">
                  <button type="button" role="tab" aria-selected={trackFilter === "all"} className={trackFilter === "all" ? "is-active" : undefined} onClick={() => setTrackFilter("all")}>
                    Tümü ({file.tracks.length + (file.stagedSrtName ? 1 : 0)})
                  </button>
                  <button type="button" role="tab" aria-selected={trackFilter === "kept"} className={trackFilter === "kept" ? "is-active" : undefined} onClick={() => setTrackFilter("kept")}>
                    Seçili ({keptCount + (file.stagedSrtName ? 1 : 0)})
                  </button>
                  <button type="button" role="tab" aria-selected={trackFilter === "subtitles"} className={trackFilter === "subtitles" ? "is-active" : undefined} onClick={() => setTrackFilter("subtitles")}>
                    Altyazı ({totalSubCount + (file.stagedSrtName ? 1 : 0)})
                  </button>
                </div>
              )}
            </div>
            {file && (
              <div className="action-row mkv-quick-sub-row">
                <button type="button" className="mkv-teal-btn" disabled={busy} onClick={handleKeepOnlyTrEnNoSdh}>
                  Yalnızca TR/EN (SDH hariç)
                </button>
                <details className="mkv-tools-menu"
                  onBlur={event => {
                    if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
                  }}
                  onKeyDown={event => {
                    if (event.key === "Escape") {
                      event.currentTarget.open = false;
                      event.currentTarget.querySelector("summary")?.focus();
                    }
                  }}>
                  <summary><FilePlus2 size={13} aria-hidden="true" /> Harici Altyazı Ekle ▾</summary>
                  <div className="mkv-tools-popover archive-tools-popover" onClick={event => {
                    if (event.target instanceof Element && event.target.closest("button")) {
                      event.currentTarget.closest("details")?.removeAttribute("open");
                    }
                  }}>
                    <button type="button" disabled={busy} onClick={() => void handleEmbedSrt(true)}>
                      Aynı adlı SRT’yi ekle
                    </button>
                    <button type="button" aria-label="Harici SRT göm" disabled={busy} onClick={() => void handleEmbedSrt()}>
                      Dosya seç (.srt / .zip / .rar)
                    </button>
                    <button type="button" disabled={busy} onClick={() => void handleMatchFolderSubtitles()}>
                      Klasörden SxxExx eşleştir (.srt)
                    </button>
                  </div>
                </details>
                <button type="button" disabled={busy} onClick={() => {
                  const clearSubs = (current: EditableFileState): EditableFileState => ({
                    ...current,
                    keptSubtitleIds: [],
                    defaultSubtitleId: undefined,
                    stagedSrtName: undefined,
                  });
                  const validChecked = checkedFileIds.filter((id) => files.some((f) => f.fileId === id));
                  if (validChecked.length > 0) {
                    setFiles((prev) => prev.map((cur) => (validChecked.includes(cur.fileId) ? clearSubs(cur) : cur)));
                    setConfirmRemux(false);
                    setStatus(`Seçili ${validChecked.length} dosyada tüm altyazı izlerini kaldırma planı hazır. Uygulamak için toplu remux işlemini onaylayın.`);
                    return;
                  }
                  updateCurrentFile(clearSubs);
                  setConfirmRemux(false);
                  setStatus("Altyazı izlerini kaldırma planı hazır. Uygulamak için remux işlemini onaylayın.");
                }}>Altyazı izlerini temizle</button>
                <details className="mkv-tools-menu"
                  onBlur={event => {
                    if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
                  }}
                  onKeyDown={event => {
                    if (event.key === "Escape") {
                      event.currentTarget.open = false;
                      event.currentTarget.querySelector("summary")?.focus();
                    }
                  }}>
                  <summary>Şablonlar ▾</summary>
                  <div className="mkv-tools-popover archive-tools-popover" onClick={event => {
                    if (event.target instanceof Element && event.target.closest("button")) {
                      event.currentTarget.closest("details")?.removeAttribute("open");
                    }
                  }}>
                    <button type="button" disabled={busy} onClick={() => applyRemuxTemplate({
                      id: "builtin-orig-tr-only", name: "Orijinal ses + yalnızca TR altyazı", audioLangs: [], keepOnlyFirstAudio: true, subLangs: ["tr"], excludeSdh: true, defaultSubLang: "tr",
                    })}>Orijinal ses + yalnızca TR altyazı</button>
                    <button type="button" disabled={busy} onClick={() => applyRemuxTemplate({
                      id: "builtin-tr", name: "Yalnızca TR ses + TR altyazı", audioLangs: ["tr"], subLangs: ["tr"], excludeSdh: true, defaultSubLang: "tr",
                    })}>Yalnızca TR ses + TR altyazı</button>
                    <button type="button" disabled={busy} onClick={() => applyRemuxTemplate({
                      id: "builtin-orig-tr", name: "Orijinal ses + TR/EN altyazı", audioLangs: [], keepOnlyFirstAudio: true, subLangs: ["tr", "en"], excludeSdh: true, defaultSubLang: "tr",
                    })}>Orijinal ses + TR/EN altyazı</button>
                    {customTemplates.map((tpl) => (
                      <button key={tpl.id} type="button" disabled={busy} onClick={() => applyRemuxTemplate(tpl)}>
                        ★ {tpl.name}
                      </button>
                    ))}
                    <button type="button" disabled={busy} onClick={saveCurrentAsTemplate}>
                      + Mevcut kuralı şablon kaydet
                    </button>
                  </div>
                </details>
              </div>
            )}
          </div>
          <div className="mkv-tracks-scroll">
          <table aria-label="MKV parçaları">
            <thead>
              <tr>
                <th>Koru</th>
                <th>Tür</th>
                <th>Dil</th>
                <th>Başlık</th>
                <th>Varsayılan</th>
                <th title="Ayrı dosyalar olarak kaydetmek için işaretleyin">Dışa aktar</th>
              </tr>
            </thead>
            <tbody>
              {visibleTracks.map(({ entry, index }) => {
                const entryAudio = entry.kind === "audio";
                const entrySub = entry.kind === "subtitles" || entry.kind === "subtitle";
                const checked =
                  entry.kind === "video"
                    ? true
                    : entryAudio
                      ? file.keptAudioIds.includes(entry.id)
                      : file.keptSubtitleIds.includes(entry.id);
                const defFlag =
                  entry.kind === "video"
                    ? entry.isDefault
                    : entryAudio
                      ? file.defaultAudioId === entry.id
                      : file.defaultSubtitleId === entry.id;
                return (
                  <tr
                    key={entry.id}
                    data-selected={index === trackIndex}
                    onClick={() => {
                      setTrackIndex(index);
                    }}
                  >
                    <td onClick={(event) => event.stopPropagation()}>
                      <input
                        type="checkbox"
                        aria-label={`Parça #${entry.id} koru`}
                        checked={checked}
                        disabled={busy || entry.kind === "video"}
                        onChange={(e) => {
                          const keep = e.target.checked;
                          updateCurrentFile((cur) => {
                            if (entryAudio) {
                              const nextAudio = keep
                                ? [...cur.keptAudioIds, entry.id]
                                : cur.keptAudioIds.filter((id) => id !== entry.id);
                              return { ...cur, keptAudioIds: nextAudio };
                            }
                            if (entrySub) {
                              const nextSub = keep
                                ? [...cur.keptSubtitleIds, entry.id]
                                : cur.keptSubtitleIds.filter((id) => id !== entry.id);
                              return {
                                ...cur,
                                keptSubtitleIds: nextSub,
                                defaultSubtitleId:
                                  !keep && cur.defaultSubtitleId === entry.id ? undefined : cur.defaultSubtitleId,
                              };
                            }
                            return cur;
                          });
                        }}
                      />
                    </td>
                    <td>
                      <button
                        type="button"
                        aria-pressed={index === trackIndex}
                      >
                        {({ video: "Video", audio: "Ses", subtitles: "Altyazı", subtitle: "Altyazı" })[entry.kind] ??
                          entry.kind}
                      </button>
                    </td>
                    <td>{file.trackLanguages[entry.id] ?? entry.language ?? "—"}</td>
                    <td>
                      {(() => {
                        const rawTitle = file.trackNames[entry.id] ?? entry.name ?? "";
                        const lang = file.trackLanguages[entry.id] ?? entry.language;
                        const norm = normalizeAudio && checked
                          ? previewNormalizedTitle(entry.kind, lang, rawTitle)
                          : undefined;
                        return (
                          <>
                            {rawTitle || "—"}
                            {norm && <span className="mkv-norm-preview"> → {norm}</span>}
                          </>
                        );
                      })()}
                    </td>
                    <td>{defFlag ? "Evet" : "Hayır"}</td>
                    <td onClick={event => event.stopPropagation()}>
                      <input type="checkbox" aria-label={`Parça #${entry.id} dışa aktar`}
                        disabled={busy} checked={exportIds.includes(entry.id)}
                        onChange={event => {
                          const add = event.target.checked;
                          if (add) setTrackIndex(index);
                          setExportIds(ids => add ? [...ids, entry.id] : ids.filter(id => id !== entry.id));
                        }} />
                    </td>
                  </tr>
                );
              })}
              {file?.stagedSrtName && (
                <tr className="mkv-staged-srt-row">
                  <td>
                    <input
                      type="checkbox"
                      aria-label="Harici SRT göm"
                      checked
                      disabled={busy}
                      onChange={() => {
                        updateCurrentFile((cur) => ({
                          ...cur,
                          stagedSrtName: undefined,
                          stagedSrtLanguage: undefined,
                          stagedSrtTitle: undefined,
                        }));
                        setStatus("Harici SRT gömme listesinden çıkarıldı.");
                      }}
                    />
                  </td>
                  <td><strong>Altyazı (Harici)</strong></td>
                  <td>
                    <select
                      aria-label="Harici SRT dili"
                      value={file.stagedSrtLanguage ?? "und"}
                      disabled={busy}
                      onChange={(e) =>
                        updateCurrentFile((cur) => ({ ...cur, stagedSrtLanguage: e.target.value }))
                      }
                    >
                      <option value="tur">tur (Türkçe)</option>
                      <option value="eng">eng (English)</option>
                      <option value="deu">deu (Deutsch)</option>
                      <option value="fra">fra (Français)</option>
                      <option value="spa">spa (Español)</option>
                      <option value="ita">ita (Italiano)</option>
                      <option value="por">por (Português)</option>
                      <option value="rus">rus (Русский)</option>
                      <option value="ara">ara (العربية)</option>
                      <option value="jpn">jpn (日本語)</option>
                      <option value="kor">kor (한국어)</option>
                      <option value="hin">hin (हिन्दी)</option>
                      <option value="und">und (Belirsiz)</option>
                    </select>
                  </td>
                  <td>
                    <input
                      type="text"
                      aria-label="Harici SRT parça adı"
                      placeholder={
                        ({
                          tur: "Türkçe",
                          eng: "İngilizce",
                          deu: "Almanca",
                          fra: "Fransızca",
                          spa: "İspanyolca",
                          ita: "İtalyanca",
                          por: "Portekizce",
                          rus: "Rusça",
                          ara: "Arapça",
                          jpn: "Japonca",
                          kor: "Korece",
                          hin: "Hintçe",
                        } as Record<string, string>)[file.stagedSrtLanguage ?? ""] ?? file.stagedSrtName
                      }
                      value={file.stagedSrtTitle ?? ""}
                      disabled={busy}
                      onChange={(e) =>
                        updateCurrentFile((cur) => ({ ...cur, stagedSrtTitle: e.target.value }))
                      }
                    />
                  </td>
                  <td><strong className="mkv-staged-badge">Evet (Gömülecek)</strong></td>
                  <td>—</td>
                </tr>
              )}
              {!file && (
                <tr>
                  <td colSpan={6} className="operation-hint">İncelemek için yukarıdan bir MKV dosyası seçin.</td>
                </tr>
              )}
            </tbody>
          </table>
          </div>
        </section>

        <div
          className="mkv-col-splitter"
          role="separator"
          aria-orientation="vertical"
          aria-label="Parçalar ve Remux sütunlarını boyutlandır"
          title="Sürükleyerek genişliği ayarla · Sıfırlamak için çift tıkla"
          onPointerDown={startColumnsResize}
          onDoubleClick={() => setTracksColPct(null)}
        />

        <section className="release-data-panel mkv-inspector-card">
          <div className="mkv-card-head mkv-card-head-row">
            <h2>Seçili Parça &amp; Remux</h2>
            {file && (
              <button type="button" className="mkv-sm-btn" disabled={busy} onClick={() => void handleSyncInternalTitle()}>
                İç başlığı dosya adıyla eşitle
              </button>
            )}
          </div>
          {track && file ? (
            <div className="mkv-inspector-body">
              <div className="mkv-track-meta-strip" aria-label="Seçili parça özeti">
                <span className="mkv-meta-pill is-kind">
                  #{track.id} · {({ video: "Video", audio: "Ses", subtitles: "Altyazı", subtitle: "Altyazı" })[track.kind] ?? track.kind}
                </span>
                {track.codec && <span className="mkv-meta-pill">{track.codec}</span>}
                <span className="mkv-meta-pill">{file.trackLanguages[track.id] ?? track.language ?? "—"}</span>
                {track.channels != null && Number(track.channels) > 0 && (
                  <span className="mkv-meta-pill">{track.channels} kanal</span>
                )}
                <span className={`mkv-meta-pill${isDefault ? " is-default" : ""}`}>
                  {isDefault ? "Varsayılan" : "Varsayılan değil"}
                </span>
              </div>

              {(isAudio || isSub) && (
                <div className="mkv-track-editor">
                  <div className="mkv-track-editor-fields">
                    <label className="mkv-field-stack mkv-field-lang">
                      <span>Dil (ISO)</span>
                      <input
                        aria-label="Parça dili"
                        className="compact-input"
                        value={file.trackLanguages[track.id] ?? track.language ?? ""}
                        placeholder="tur / eng"
                        disabled={busy || !isKept}
                        onChange={(e) => {
                          const val = e.target.value;
                          updateCurrentFile((cur) => ({
                            ...cur,
                            trackLanguages: { ...cur.trackLanguages, [track.id]: val },
                          }));
                        }}
                      />
                    </label>
                    <div className="mkv-field-stack">
                      <span>Parça başlığı</span>
                      <span className="mkv-clearable-input">
                        <input
                          aria-label="Parça başlığı"
                          value={file.trackNames[track.id] ?? track.name ?? ""}
                          placeholder="İsteğe bağlı başlık"
                          disabled={busy || !isKept}
                          onChange={(e) => {
                            const val = e.target.value;
                            updateCurrentFile((cur) => ({
                              ...cur,
                              trackNames: { ...cur.trackNames, [track.id]: val },
                            }));
                          }}
                        />
                        {Boolean((file.trackNames[track.id] ?? track.name ?? "").length) && !busy && isKept && (
                          <button
                            type="button"
                            className="mkv-input-clear-btn"
                            aria-label="Parça başlığını temizle"
                            title="Başlığı temizle"
                            onClick={() =>
                              updateCurrentFile((cur) => ({
                                ...cur,
                                trackNames: { ...cur.trackNames, [track.id]: "" },
                              }))
                            }
                          >
                            ×
                          </button>
                        )}
                      </span>
                    </div>
                  </div>
                  <label className="mkv-track-default-check">
                    <input
                      type="checkbox"
                      checked={isDefault}
                      disabled={busy || !isKept}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        updateCurrentFile((cur) =>
                          isAudio
                            ? { ...cur, defaultAudioId: checked ? track.id : undefined }
                            : { ...cur, defaultSubtitleId: checked ? track.id : undefined },
                        );
                      }}
                    />
                    <span>Varsayılan parça olarak işaretle</span>
                  </label>
                </div>
              )}

              <div className="mkv-export-box">
                <div className={`mkv-export-formats${exportKinds.length === 1 ? " is-single" : ""}`}>
                  {exportKinds.map(kind => {
                    const title = kind === "video" ? "Video" : kind === "audio" ? "Ses" : "Altyazı";
                    return <div className="mkv-export-format-row" key={kind}>
                      <span>{exporting.length === 1 ? `Parça #${exporting[0].id} · Biçim` : title}</span>
                      <select
                        aria-label={exportKinds.length === 1 ? "Parça dışa aktarma biçimi" : `${title} biçimi`}
                        value={chosenFormat(kind)}
                        onChange={e => setFormats({ ...formats, [kind]: e.target.value })}
                        disabled={busy}
                      >
                        {exportFormatsForKind(kind).map(fmt => (
                          <option key={fmt} value={fmt}>
                            {fmt === "MKV" ? "MKV (özgün)" : fmt === "Özgün ses" ? "MKA (özgün)" : fmt === "Özgün altyazı" ? "MKS (özgün)" : fmt}
                          </option>
                        ))}
                      </select>
                    </div>;
                  })}
                </div>
                <div className="action-row mkv-export-actions">
                  <button type="button" disabled={busy || !exporting.length} onClick={() => void handleExtractTrack()}>
                    <Download size={15} /> {exporting.length > 1 ? `${exporting.length} parçayı dışa aktar` : "Parçayı dışa aktar"}
                  </button>
                  {onOpenSubtitleInStudio && (track.kind === "subtitles" || track.kind === "subtitle") && (
                    <button type="button" className="mkv-teal-btn" disabled={busy} onClick={() => void handleOpenSubtitleInStudio()}>
                      Stüdyoda düzenle
                    </button>
                  )}
                  {marked.length > 0 && <button type="button" disabled={busy} onClick={() => setExportIds([])}>Seçimi kaldır</button>}
                  <button type="button" disabled={busy} onClick={handleAddToMergeBasket}>
                    <Layers size={15} /> Birleştirmeye ekle
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <p className="operation-hint">Özelliklerini görmek ve düzenlemek için bir parça seç.</p>
          )}
          {file && (
            <div className="mkv-remux-box">
              <p className="mkv-remux-summary">
                Özet: <strong>{totalVideoCount} video · {file.keptAudioIds.length} ses · {file.keptSubtitleIds.length} altyazı</strong> korunacak
                {file.stagedSrtName ? ` + 1 harici SRT gömülecek` : ""}
                {removedSubCount > 0 ? ` (${removedSubCount} altyazı kaldırılacak)` : ""}
              </p>
              <label className="mkv-remux-check">
                <input type="checkbox" checked={normalizeAudio} onChange={(e) => setNormalizeAudio(e.target.checked)} /> Parça adlarını temiz Türkçe dil standardına çek (Türkçe / İngilizce)
              </label>
              <label className="mkv-remux-check">
                <input type="checkbox" checked={keepBackup} onChange={(e) => setKeepBackup(e.target.checked)} /> .backup yedeği koru
              </label>
              {!confirmRemux ? (
                <div className="mkv-remux-btn-group">
                  <button
                    type="button"
                    className="release-primary mkv-remux-btn"
                    disabled={busy}
                    onClick={() => {
                      setRemuxScope("current");
                      setConfirmRemux(true);
                    }}
                  >
                    Paketle
                  </button>
                  {files.length > 1 && (
                    <button
                      type="button"
                      className="mkv-teal-btn mkv-remux-btn"
                      title={checkedFileCount > 0 ? `Seçili ${checkedFileCount} dosyayı remuxla` : `Tüm ${files.length} dosyayı remuxla`}
                      aria-label={checkedFileCount > 0 ? `(${checkedFileCount}) Seçiliyi paketle` : `(${files.length}) Tümünü paketle`}
                      disabled={busy}
                      onClick={() => {
                        setRemuxScope("batch");
                        setConfirmRemux(true);
                      }}
                    >
                      {checkedFileCount > 0
                        ? `(${checkedFileCount}) Seçiliyi paketle`
                        : `(${files.length}) Tümünü paketle`}
                    </button>
                  )}
                </div>
              ) : (
                <div className="mkv-confirm-bar" role="region" aria-label="Remux onayı">
                  <span className="mkv-confirm-text">
                    {remuxScope === "batch"
                      ? (() => {
                          const cnt = checkedFileIds.filter((id) => files.some((f) => f.fileId === id)).length;
                          return cnt > 0
                            ? `Seçili ${cnt} MKV dosyası sırayla yeniden paketlensin mi?`
                            : `Listedeki tüm ${files.length} MKV dosyası sırayla yeniden paketlensin mi?`;
                        })()
                      : "Seçili parça planıyla MKV yeniden paketlensin mi?"}
                  </span>
                  <div className="mkv-confirm-actions">
                    <button type="button" disabled={busy} onClick={() => setConfirmRemux(false)}>
                      Vazgeç
                    </button>
                    <button
                      type="button"
                      className="release-primary"
                      disabled={busy}
                      onClick={() => void (remuxScope === "batch" ? handleConfirmedBatchRemux() : handleConfirmedRemux())}
                    >
                      Onayla ve Remux başlat
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      </div>
      )}

      {mkvTab === "clip" && (
        <section className="release-data-panel mkv-clip-card">
          <div className="mkv-card-head mkv-card-head-row">
            <h2><Scissors size={15} /> Kesit Alma ve Çoklu Parça Birleştirme (FFmpeg)</h2>
          </div>
          {file ? (
            <div className="mkv-clip-body">
              <form className="action-row" onSubmit={(e) => void handleClipSubmit(e)}>
                <label>
                  Başlangıç (ms){" "}
                  <input type="number" name="startMs" min={0} defaultValue={0} required disabled={busy} />
                </label>
                <label>
                  Bitiş (ms){" "}
                  <input type="number" name="endMs" min={100} defaultValue={10000} required disabled={busy} />
                </label>
                <label>
                  Kapsayıcı{" "}
                  <select name="clipFormat" defaultValue="MKV" disabled={busy}>
                    <option value="MKV">MKV (Hızlı kopya)</option>
                    <option value="MP4">MP4 (H.264/AAC)</option>
                  </select>
                </label>
                <button type="submit" className="release-primary" disabled={busy}>
                  Kesit dışa aktar
                </button>
              </form>
              {mergeBasket.length > 0 ? (
                <div className="action-row mkv-merge-bar">
                  <span>Birleştirme sepeti ({mergeBasket.length}): {mergeBasket.map((m) => m.label).join(" + ")}</span>
                  <button type="button" className="release-primary" disabled={busy} onClick={() => void handleMergeExecute()}>
                    Yeni MKV olarak birleştir
                  </button>
                  <button type="button" disabled={busy} onClick={() => setMergeBasket([])}>
                    Sepeti temizle
                  </button>
                </div>
              ) : (
                <p className="operation-hint">Parçalar &amp; Remux sekmesinden “Birleştirmeye ekle”yi kullanın.</p>
              )}
            </div>
          ) : (
            <p className="operation-hint">Kesit almak veya parça birleştirmek için önce yukarıdan bir MKV dosyası seçin.</p>
          )}
        </section>
      )}
    </div>
  );
}
