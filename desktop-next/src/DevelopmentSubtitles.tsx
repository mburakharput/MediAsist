import { FeedbackNotice } from "./FeedbackNotice";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent } from "react";
import { AudioWaveform, Check, Clock, FilePlus2, FolderOpen, History, Gauge, Languages, Link2, PenLine, Save, Search, Sparkles, X } from "lucide-react";
import {
  analyzeBatchAutoSync,
  analyzeSelectedAutoSync,
  applyNativeTurkishProposals,
  addSubtitlePairingSources,
  applySelectedSubtitlePairing,
  auditDevelopmentSeason,
  auditSelectedSubtitleSeason,
  batchInsertTextToSelectedSrts,
  compareDevelopmentSubtitles,
  diagnoseWordSubtitleConnection,
  embedStudioSubtitleToMkv,
  type SubtitleExportFormat,
  exportDevelopmentSubtitle,
  extractDevelopmentWaveform,
  extractSelectedWaveform,
  getTranslationSessionStatus,
  inspectNativeTurkishSubtitle,
  inspectSubtitleQuality,
  inspectWordSubtitleCues,
  loadStudioDraftSession,
  openDevelopmentSubtitle,
  openDroppedSubtitle,
  openSelectedSubtitle,
  openSelectedSubtitleFolder,
  openSubtitleReference,
  placeWaveformBoundary,
  previewPairingVideo,
  previewSelectedSubtitlePairing,
  publishBatchAutoSync,
  saveDevelopmentDualSubtitles,
  saveDevelopmentSubtitleVersioned,
  saveSelectedSubtitleInPlace,
  saveSelectedSubtitlePair,
  searchOpenSubtitles,
  downloadOpenSubtitlesSubtitle,
  downloadOpenSubtitlesForPairing,
  searchTmdbPosters,
  fetchTmdbPosterPreview,
  enrichPosterMetadata,
  openImdbPage,
  type OpenSubtitlesResultDto,
  saveStudioDraftSession,
  seekStudioPreviewVideo,
  selectStudioPreviewVideo,
  transcodeStudioPreviewVideo,
  selectWaveformTools,
  suggestDevelopmentOverlaps,
  switchSelectedSubtitleBatchItem,
  transformDevelopmentCues,
  translateSubtitleCuesSession,
  writeSelectedSubtitle,
  batchProcessSeasonSubtitles,
  type SubtitleOutputEncoding,
  type BatchAutoSyncReportDto,
  type NativeTurkishProposalDto,
  type SingleAutoSyncResultDto,
  type StudioVideoPreviewDto,
  type SubtitleComparisonSummaryDto,
  type SubtitleCue,
  type SubtitleDocumentDto,
  type SubtitlePairingPreviewDto,
  type SubtitleQualityFinding,
  type SubtitleTransformRequest,
  type TranslationSessionStatusDto,
  type WaveformSummaryDto,
  type WordDiagnosisDto,
} from "./services/native";
import VirtualizedSubtitleTable, { formatTimestampMs } from "./VirtualizedSubtitleTable";
import SubtitleWaveform from "./SubtitleWaveform";
import SubtitleVideoPlayer from "./SubtitleVideoPlayer";
import SyncCuePanel from "./SyncCuePanel";
import TranslationConnectionModal from "./TranslationConnectionModal";
import SubtitleRecapTools from "./SubtitleRecapTools";
import SubtitleToolbar from "./SubtitleToolbar";
import SubtitleTranslatorMode from "./SubtitleTranslatorMode";
import SubtitleCueEditor from "./SubtitleCueEditor";
import SubtitleAuditPanel, { SubtitleFixReview } from "./SubtitleAuditPanel";
import { MultiPointSync, smartSubtitleLines, suggestedDurations, syncWithPoints, visibleSubtitleText } from "./SubtitleStudioTools";
import {
  DEFAULT_AUDIT_THRESHOLDS,
  applyAuditFixesToCues,
  runUnifiedSubtitleAudit,
  type AuditItem,
  type AuditThresholds,
} from "./subtitleAudit";
import NativeDrop from "./NativeDrop";

const QUALITY_PAGE_SIZE = 25;

function clampVideoStageHeight(height: number) {
  return Math.max(120, Math.min(800, window.innerHeight - 270, Math.round(height)));
}

function parseTimestampMs(raw: string): number | null {
  const m = raw.trim().match(/^(\d{1,2}):([0-5]\d):([0-5]\d)[,.](\d{3})$/);
  if (!m) return null;
  return (Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3])) * 1000 + Number(m[4]);
}

interface Props {
  previewSize?: string;
  previewContrast?: boolean;
  filePicker?: boolean;
  active?: boolean;
  mkvSubtitleHandoff?: { seq: number; dropId: number; path: string; mkvFileId: number; mkvFileName: string };
  onReturnSubtitleToMkv?: (fileId: number, path: string) => void;
}

function pairRowStatus(row: SubtitlePairingPreviewDto["rows"][number]) {
  if (!row.sourceName) return "unmatched";
  if (!row.blocked && row.videoName) return "ready";
  return row.state.startsWith("Birden fazla") || row.videoName ? "ambiguous" : "unmatched";
}

function deriveOpenSubtitlesEpisodes(
  videoNames: string[],
): Array<{ code: string; query: string; videoName: string }> {
  const seen = new Set<string>();
  const out: Array<{ code: string; query: string; videoName: string }> = [];
  for (const raw of videoNames) {
    const trimmed = raw.trim();
    if (!trimmed) continue;
    const base = trimmed.replace(/\.[^.]+$/, "");
    const epMatch = base.match(/^(.*?)[.\s_-]+(S\d{1,2}E\d{1,3})\b/i);
    if (!epMatch) continue;
    const title = epMatch[1].replace(/[._]+/g, " ").replace(/\s+/g, " ").trim();
    const code = epMatch[2].toUpperCase();
    if (seen.has(code)) continue;
    seen.add(code);
    out.push({
      code,
      query: title ? `${title} ${code}` : code,
      videoName: trimmed,
    });
  }
  return out.sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true }));
}

function deriveOpenSubtitlesQuery(videoNames: string[]): string {
  const first = videoNames[0]?.trim();
  if (!first) return "";
  const base = first.replace(/\.[^.]+$/, "");
  const epMatch = base.match(/^(.*?)[.\s_-]+(S\d{1,2}E\d{1,3})\b/i);
  if (epMatch) {
    const title = epMatch[1].replace(/[._]+/g, " ").replace(/\s+/g, " ").trim();
    if (!title) return epMatch[2].toUpperCase();
    return `${title} ${epMatch[2].toUpperCase()}`;
  }
  return base
    .replace(/\b(2160p|1080p|720p|480p|4k|uhd|webrip|web-dl|web|bluray|bdrip|brrip|hdrip|hdtv|x264|x265|hevc|h\.?264|h\.?265|aac|ac3|dts|ddp?\d\.?\d|remux|proper|repack).*$/i, "")
    .replace(/[._]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

const STANDARD_SUBTITLE_FPS: ReadonlyArray<{ label: string; rate: number }> = [
  { label: "23.976", rate: 24000 / 1001 },
  { label: "24", rate: 24 },
  { label: "25", rate: 25 },
  { label: "29.97", rate: 30000 / 1001 },
  { label: "30", rate: 30 },
];

function detectSubtitleFps(cues: SubtitleCue[], fileName?: string): string {
  if (fileName) {
    const tag = fileName.match(/(?:^|[^0-9])(23[.,]976|23[.,]98|24|25|29[.,]97|30|50|59[.,]94|60)\s*fps(?=$|[^a-z0-9])/i);
    if (tag) {
      const normalized = tag[1].replace(",", ".");
      return normalized === "23.98" ? "23.976" : normalized;
    }
  }
  const samples: number[] = [];
  for (let i = 0; i < cues.length && samples.length < 240; i++) {
    const s = cues[i].start;
    const e = cues[i].end;
    if (s > 0 && s % 100 !== 0) samples.push(s);
    if (e > 0 && e % 100 !== 0) samples.push(e);
  }
  if (samples.length < 6) return "";
  const scored = STANDARD_SUBTITLE_FPS.map(({ label, rate }) => {
    let hits = 0;
    for (const ms of samples) {
      const frame = Math.round((ms * rate) / 1000);
      const expected = (frame * 1000) / rate;
      if (Math.abs(ms - expected) <= 1.5) hits++;
    }
    return { label, ratio: hits / samples.length };
  }).sort((a, b) => b.ratio - a.ratio);
  const best = scored[0];
  const second = scored[1];
  if (best.ratio >= 0.55 && (best.ratio - second.ratio >= 0.12 || best.ratio >= 0.8)) {
    return best.label;
  }
  return "";
}

export default function DevelopmentSubtitles({
  previewSize = "Normal",
  previewContrast = true,
  filePicker = false,
  active = true,
  mkvSubtitleHandoff,
  onReturnSubtitleToMkv,
}: Props) {
  const [activeMkvBridge, setActiveMkvBridge] = useState<{ mkvFileId: number; mkvFileName: string; path: string }>();
  const lastMkvHandoffSeqRef = useRef(0);
  const [timingToolsOpen, setTimingToolsOpen] = useState(false);
  const [shiftOffset, setShiftOffset] = useState("");
  const [shiftStep, setShiftStep] = useState(500);
  const [syncMode, setSyncMode] = useState<"manual" | "auto" | "batch">("manual");
  const [batchSelection, setBatchSelection] = useState<string[]>([]);
  const [pairFilter, setPairFilter] = useState<"all" | "ready" | "ambiguous" | "unmatched">("all");
  const [pairDetails, setPairDetails] = useState(false);
  const [pairSelectedVideo, setPairSelectedVideo] = useState("");
  const [pairPreviewVideo, setPairPreviewVideo] = useState<StudioVideoPreviewDto>();
  const [studioTab, setStudioTab] = useState<"Düzenleme" | "Eşleştirme" | "Senkron" | "Altyazı Bul" | "Çeviri">("Düzenleme");
  const [relative, setRelative] = useState("ornek.srt");
  const [compareRelative, setCompareRelative] = useState("kaynak.en.srt");
  const [videoRelative, setVideoRelative] = useState("Bölüm.mkv");
  const [fps, setFps] = useState("");
  const [doc, setDoc] = useState<SubtitleDocumentDto>();
  const [selectionId, setSelectionId] = useState<number>();
  const [availableFiles, setAvailableFiles] = useState<string[]>([]);
  const [activeFileIndex, setActiveFileIndex] = useState(0);
  const [embeddedMkvTarget, setEmbeddedMkvTarget] = useState<string>();
  const [cues, setCues] = useState<SubtitleCue[]>([]);
  const [undoStack, setUndoStack] = useState<SubtitleCue[][]>([]);
  const [redoStack, setRedoStack] = useState<SubtitleCue[][]>([]);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [reveal, setReveal] = useState<{ index: number }>();
  const [dualMode, setDualMode] = useState(false);
  const [secondDoc, setSecondDoc] = useState<SubtitleDocumentDto>();
  const [secondSelectionId, setSecondSelectionId] = useState<number>();
  const [secondCues, setSecondCues] = useState<SubtitleCue[]>([]);
  const [secondIndex, setSecondIndex] = useState(0);
  const [secondReveal, setSecondReveal] = useState<{ index: number }>();
  const [auditTarget, setAuditTarget] = useState<"primary" | "secondary">("primary");
  const [comparison, setComparison] = useState<SubtitleComparisonSummaryDto>();
  const [turkishSummary, setTurkishSummary] = useState<string>();
  const [waveformInfo, setWaveformInfo] = useState<string>();
  const [waveform, setWaveform] = useState<WaveformSummaryDto>();
  const [previewAudioOrdinal, setPreviewAudioOrdinal] = useState<number>();
  useEffect(() => {
    if (!mkvSubtitleHandoff || mkvSubtitleHandoff.seq === lastMkvHandoffSeqRef.current) return;
    lastMkvHandoffSeqRef.current = mkvSubtitleHandoff.seq;
    setActiveMkvBridge({
      mkvFileId: mkvSubtitleHandoff.mkvFileId,
      mkvFileName: mkvSubtitleHandoff.mkvFileName,
      path: mkvSubtitleHandoff.path,
    });
    setStudioTab("Düzenleme");
    void handleOpen(mkvSubtitleHandoff.dropId);
  }, [mkvSubtitleHandoff]);

  async function handleSeasonBatch(mode: "utf8" | "tdk" | "shift" | "fps") {
    if (busy) return;
    let offsetMs: number | undefined;
    let sourceFps: number | undefined;
    let targetFps: number | undefined;
    if (mode === "shift") {
      const parsed = Number((shiftOffset || String(shiftStep)).replace(",", "."));
      if (!Number.isFinite(parsed) || parsed === 0) {
        setStatus("Toplu kaydırma için geçerli bir milisaniye değeri girin (ör. 500 veya -500).");
        return;
      }
      offsetMs = Math.round(parsed);
    }
    if (mode === "fps") {
      sourceFps = Number(fps.trim().replace(",", ".")) || 23.976;
      targetFps = sourceFps === 25 ? 23.976 : 25;
    }
    setBusy(true);
    setStatus("Sezon klasöründeki .srt dosyaları işleniyor…");
    try {
      const res = await batchProcessSeasonSubtitles(mode, { offsetMs, sourceFps, targetFps });
      setStatus(res.summary);
    } catch (cause) {
      setStatus(typeof cause === "object" && cause !== null && "message" in cause
        ? String(cause.message) : "Sezonluk toplu işlem tamamlanamadı.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReturnToMkv() {
    if (!activeMkvBridge || !doc || selectionId === undefined || !onReturnSubtitleToMkv || busy) return;
    setBusy(true);
    try {
      await saveSelectedSubtitleInPlace(selectionId, doc.sha256, cues, false);
      onReturnSubtitleToMkv(activeMkvBridge.mkvFileId, activeMkvBridge.path);
    } catch (cause) {
      setStatus(typeof cause === "object" && cause !== null && "message" in cause
        ? String(cause.message) : "Altyazı MKV'ye geri aktarılamadı.");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    setWaveform(undefined);
    setWaveformLinked(false);
  }, [previewAudioOrdinal]);
  const [waveformPosition, setWaveformPosition] = useState(0);
  const [seasonSummary, setSeasonSummary] = useState<string>();
  const [status, setStatus] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [qualityReport, setQualityReport] = useState<{ cues: SubtitleCue[]; findings: SubtitleQualityFinding[] }>();
  const [qualityPage, setQualityPage] = useState(0);
  const [showTimingColumns, setShowTimingColumns] = useState(false);
  const [showCpsColumn, setShowCpsColumn] = useState(true);
  const [syncCuePanelHeight, setSyncCuePanelHeight] = useState<number | null>(null);
  const [studioColPct, setStudioColPct] = useState<number | null>(null);
  const [videoStageHeight, setVideoStageHeight] = useState<number | null>(null);
  const videoResizeStart = useRef<{ y: number; height: number } | null>(null);
  const syncGridColRef = useRef<HTMLDivElement>(null);
  const studioColsRef = useRef<HTMLDivElement>(null);
  const workScrollRef = useRef<HTMLDivElement>(null);
  const [markedForReview, setMarkedForReview] = useState<Set<SubtitleCue>>(() => new Set());
  const markSource = useRef<string | undefined>(undefined);
  function restoreReviewMarks(source: string, rows: SubtitleCue[]) {
    markSource.current = source;
    try {
      const saved: unknown = JSON.parse(localStorage.getItem(`mediasist.subtitle.marks.${source}`) ?? "[]");
      setMarkedForReview(new Set(Array.isArray(saved) ? rows.filter((_, index) => saved.includes(index)) : []));
    } catch { setMarkedForReview(new Set()); }
  }

  function toggleReviewMark(cue: SubtitleCue) {
    const next = new Set(markedForReview);
    if (next.has(cue)) next.delete(cue);
    else next.add(cue);
    setMarkedForReview(next);
    try {
      if (markSource.current) localStorage.setItem(`mediasist.subtitle.marks.${markSource.current}`,
        JSON.stringify(cues.flatMap((row, index) => next.has(row) ? [index] : [])));
    } catch { /* Keep the marks for this session. */ }
  }
  const [toolReview, setToolReview] = useState<{ title: string; source: SubtitleCue[]; items: AuditItem[] }>();
  const [auditPreviewOpen, setAuditPreviewOpen] = useState(false);
  const [auditOpen, setAuditOpen] = useState(false);
  const [findQuery, setFindQuery] = useState("");
  const [findCaseSensitive, setFindCaseSensitive] = useState(false);
  const [findWholeWord, setFindWholeWord] = useState(false);
  const [turkishProposalCues, setTurkishProposalCues] = useState<SubtitleCue[]>();
  const [auditThresholds, setAuditThresholds] = useState<AuditThresholds>(DEFAULT_AUDIT_THRESHOLDS);
  const [previewVideo, setPreviewVideo] = useState<StudioVideoPreviewDto>();
  const [videoSeekRequest, setVideoSeekRequest] = useState<{ seq: number; ms: number; autoPlay?: boolean }>();
  const [videoPosition, setVideoPosition] = useState(0);
  const [shiftScope, setShiftScope] = useState<"all" | "selected" | "marked" | "following">("all");
  const [markedShiftRows, setMarkedShiftRows] = useState<ReadonlySet<number>>(() => new Set());
  const [waveformLinked, setWaveformLinked] = useState(false);
  const [waveformBins, setWaveformBins] = useState(4000);
  const [turkishProposals, setTurkishProposals] = useState<NativeTurkishProposalDto[]>([]);
  const [wordDiagnosis, setWordDiagnosis] = useState<WordDiagnosisDto>();
  const [translationModalOpen, setTranslationModalOpen] = useState(false);
  const [toolbarMenuOpen, setToolbarMenuOpen] = useState(false);
  const [translationStatus, setTranslationStatus] = useState<TranslationSessionStatusDto>({
    active: false,
    provider: null,
    hasRegion: false,
  });
  const [singleSyncResult, setSingleSyncResult] = useState<SingleAutoSyncResultDto>();
  const [batchSyncReport, setBatchSyncReport] = useState<BatchAutoSyncReportDto>();
  const [pairingNotice, setPairingNotice] = useState<string>();
  const [osQuery, setOsQuery] = useState("");
  const [osLang, setOsLang] = useState("tr");
  const [osResults, setOsResults] = useState<OpenSubtitlesResultDto[]>([]);
  const [osBusy, setOsBusy] = useState(false);
  const [osNotice, setOsNotice] = useState<string>();
  const [osPoster, setOsPoster] = useState<{ tmdbId?: number; title: string; originalTitle?: string; year: string; kind: "Dizi" | "Film"; mediaLabel?: string; overview: string; image?: string; imdbId?: string; imdbRating?: string; genres?: string; network?: string; tmdbRating?: string }>();
  const [osSelectedId, setOsSelectedId] = useState<number>();
  const [osEpisodes, setOsEpisodes] = useState<Array<{ code: string; query: string; videoName: string }>>([]);
  const [osActiveEpisode, setOsActiveEpisode] = useState<string>("");
  const [osEpisodeResults, setOsEpisodeResults] = useState<Record<string, OpenSubtitlesResultDto[]>>({});
  const [osPreloadProgress, setOsPreloadProgress] = useState<{ done: number; total: number } | null>(null);
  const osScanTokenRef = useRef(0);
  const osActiveEpisodeRef = useRef("");
  osActiveEpisodeRef.current = osActiveEpisode;
  const [pairingPreview, setPairingPreview] = useState<SubtitlePairingPreviewDto>();
  const [pairKeepLang, setPairKeepLang] = useState(true);
  const [pairKeepForced, setPairKeepForced] = useState(true);
  const [pairKeepSdh, setPairKeepSdh] = useState(true);
  const [pairRenameVideo, setPairRenameVideo] = useState(false);
  const [pairManualMap, setPairManualMap] = useState<Record<string, string>>({});
  const [batchInsertText, setBatchInsertText] = useState("");
  const [batchInsertPos, setBatchInsertPos] = useState<"start" | "end" | "custom">("start");
  const [batchInsertStart, setBatchInsertStart] = useState("00:00:01,000");
  const [batchInsertEnd, setBatchInsertEnd] = useState("00:00:04,000");
  const [batchInsertInPlace, setBatchInsertInPlace] = useState(false);
  const [confirmInPlaceSave, setConfirmInPlaceSave] = useState(false);
  const [wideEditLayout, setWideEditLayout] = useState(() => window.matchMedia?.("(min-width: 1151px)").matches ?? false);
  useEffect(() => {
    const query = window.matchMedia?.("(min-width: 1151px)");
    if (!query) return;
    const update = () => setWideEditLayout(query.matches);
    query.addEventListener("change", update);
    update();
    return () => query.removeEventListener("change", update);
  }, []);
  const [auxTab, setAuxTab] = useState<"bul" | "kodlama" | "onceki" | "imza" | "word" | "ceviri" | "">("");
  const [translateTargetLang, setTranslateTargetLang] = useState("tr");
  const [translatedDrafts, setTranslatedDrafts] = useState<Record<number, string>>({});
  const [translateBusy, setTranslateBusy] = useState(false);
  const [videoCollapsed, setVideoCollapsed] = useState(false);
  const previewSeekTicketRef = useRef(0);

  const openTranslationModal = useCallback(() => setTranslationModalOpen(true), []);

  useEffect(() => {
    setMarkedShiftRows(new Set());
  }, [selectionId, doc?.relative, cues.length]);

  function extractError(error: unknown): string {
    return typeof error === "object" && error !== null && "message" in error
      ? String((error as { message: unknown }).message)
      : String(error);
  }

  function pushCues(next: SubtitleCue[]) {
    setSingleSyncResult(undefined);
    setUndoStack((prev) => [...prev.slice(-39), cues]);
    setRedoStack([]);
    setCues(next);
  }

  function handleUndo() {
    if (busy || undoStack.length === 0) return;
    setSingleSyncResult(undefined);
    const prev = undoStack[undoStack.length - 1];
    setUndoStack((s) => s.slice(0, -1));
    setRedoStack((r) => [...r, cues]);
    setCues(prev);
    setStatus("Son düzenleme geri alındı.");
  }

  function handleRedo() {
    if (busy || redoStack.length === 0) return;
    setSingleSyncResult(undefined);
    const next = redoStack[redoStack.length - 1];
    setRedoStack((r) => r.slice(0, -1));
    setUndoStack((s) => [...s, cues]);
    setCues(next);
    setStatus("Düzenleme yeniden uygulandı.");
  }

  function confirmDiscardEdits(message = "Kaydedilmemiş altyazı düzenlemeleri var. Yeni dosya açılsın mı?") {
    const changed = (doc && cues !== doc.cues && JSON.stringify(cues) !== JSON.stringify(doc.cues))
      || (secondDoc && secondCues !== secondDoc.cues && JSON.stringify(secondCues) !== JSON.stringify(secondDoc.cues));
    return !changed || window.confirm(message);
  }

  function resetSyncWorkspace() {
    previewSeekTicketRef.current += 1;
    setVideoSeekRequest(undefined);
    setVideoPosition(0);
    setWaveform(undefined);
    setWaveformPosition(0);
    setWaveformLinked(false);
    setSingleSyncResult(undefined);
    setBatchSyncReport(undefined);
    setShiftScope("all");
  }

  function handleCloseSubtitle() {
    if (!doc || busy || !confirmDiscardEdits("Kaydedilmemiş altyazı düzenlemeleri var. Altyazılar kapatılsın mı?")) return;
    setDoc(undefined);
    markSource.current = undefined;
    setMarkedForReview(new Set());
    setSelectionId(undefined);
    setAvailableFiles([]);
    setActiveFileIndex(0);
    setEmbeddedMkvTarget(undefined);
    setCues([]);
    setSelectedIndex(0);
    setReveal(undefined);
    setUndoStack([]);
    setRedoStack([]);
    setSecondDoc(undefined);
    setSecondSelectionId(undefined);
    setSecondCues([]);
    setSecondReveal(undefined);
    setDualMode(false);
    setComparison(undefined);
    setAuditOpen(false);
    setAuditPreviewOpen(false);
    setToolReview(undefined);
    setQualityReport(undefined);
    setTurkishProposals([]);
    setConfirmInPlaceSave(false);
    setTimingToolsOpen(false);
    setToolbarMenuOpen(false);
    setAuxTab("");
    setTranslatedDrafts({});
    setShiftOffset("");
    setShiftScope("all");
    setSingleSyncResult(undefined);
    setMarkedShiftRows(new Set());
    setStatus("Altyazı kapatıldı.");
  }

  function handleClosePreviewVideo() {
    if (busy) return;
    previewSeekTicketRef.current += 1;
    setPreviewVideo(undefined);
    setVideoSeekRequest(undefined);
    setVideoPosition(0);
    setWaveformLinked(false);
    setSingleSyncResult(undefined);
    setStatus("Video önizlemesi kapatıldı.");
  }

  function requestVideoSeek(ms: number, autoPlay = false) {
    if (!previewVideo || !Number.isSafeInteger(ms) || ms < 0) return;
    setVideoSeekRequest((prev) => ({
      seq: (prev?.seq ?? 0) + 1,
      ms,
      autoPlay: autoPlay && auxTab !== "ceviri",
    }));
  }

  function selectWorkspaceCue(index: number, autoPlay = false) {
    if (busy || !cues[index]) return;
    setSelectedIndex(index);
    requestVideoSeek(cues[index].start, autoPlay);
  }

  async function handleOpen(dropId?: number) {
    if (!confirmDiscardEdits()) return;
    setStudioTab("Düzenleme");
    setBusy(true);
    setStatus("Altyazı dosyası açılıyor…");
    setComparison(undefined);
    try {
      const openFps = fps.trim() || undefined;
      const opened = dropId !== undefined ? await openDroppedSubtitle(dropId, openFps)
        : filePicker ? await openSelectedSubtitle(openFps) : undefined;
      const document = opened?.document ?? await openDevelopmentSubtitle(relative, openFps);
      setSelectionId(opened?.selectionId);
      setAvailableFiles(opened?.availableFiles ?? []);
      setActiveFileIndex(opened?.activeFileIndex ?? 0);
      setEmbeddedMkvTarget(opened?.embeddedMkvTarget);
      resetSyncWorkspace();
      setPreviewVideo(opened?.previewVideo);
      setConfirmInPlaceSave(false);
      if (filePicker) {
        setSecondDoc(undefined);
        setSecondSelectionId(undefined);
        setSecondCues([]);
        setSecondReveal(undefined);
        setDualMode(false);
      }
      setDoc(document);
      const detectedFps =
        document.fps
        || opened?.previewVideo?.videoFps
        || detectSubtitleFps(document.cues, document.relative);
      if (detectedFps) setFps(detectedFps);
      else if (!openFps) setFps("");
      restoreReviewMarks(document.sha256, document.cues);
      setCues(document.cues);
      setAuditTarget("primary");
      setAuditOpen(false);
      setQualityReport(undefined);
      setTurkishProposals([]);
      setUndoStack([]);
      setRedoStack([]);
      setSelectedIndex(0);
      setReveal(undefined);
      const batchNote = opened?.availableFiles && opened.availableFiles.length > 1
        ? ` · ${opened.availableFiles.length} dosya`
        : "";
      const videoNote = opened?.previewVideo ? ` · Video yüklendi: ${opened.previewVideo.fileName}` : "";
      setStatus(
        `Altyazı yüklendi · ${document.cues.length} satır (${document.encoding.toUpperCase()})${batchNote}${videoNote}`,
      );
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleSwitchBatchFile(index: number) {
    if (index === activeFileIndex || index < 0 || index >= availableFiles.length) return;
    if (!confirmDiscardEdits()) return;
    setBusy(true);
    setStatus(`Altyazı yükleniyor (${index + 1}/${availableFiles.length})…`);
    setComparison(undefined);
    try {
      const opened = await switchSelectedSubtitleBatchItem(index, fps.trim() || undefined);
      resetSyncWorkspace();
      if (opened.previewVideo) setPreviewVideo(opened.previewVideo);
      setSecondDoc(undefined);
      setSecondCues([]);
      setSecondSelectionId(undefined);
      setDualMode(false);
      setSelectionId(opened.selectionId);
      setAvailableFiles(opened.availableFiles ?? availableFiles);
      setActiveFileIndex(opened.activeFileIndex ?? index);
      setEmbeddedMkvTarget(opened.embeddedMkvTarget);
      setConfirmInPlaceSave(false);
      setDoc(opened.document);
      const detectedFps =
        opened.document.fps
        || opened.previewVideo?.videoFps
        || detectSubtitleFps(opened.document.cues, opened.document.relative);
      setFps(detectedFps);
      restoreReviewMarks(opened.document.sha256, opened.document.cues);
      setCues(opened.document.cues);
      setUndoStack([]);
      setRedoStack([]);
      setSelectedIndex(0);
      setReveal(undefined);
      setStatus(
        `Altyazı yüklendi (${index + 1}/${availableFiles.length}) · ${opened.document.cues.length} satır (${opened.document.encoding.toUpperCase()})`,
      );
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  function handleLoad10kSynthetic() {
    const generated: SubtitleCue[] = Array.from({ length: 10_000 }, (_, i) => ({
      start: i * 2500 + 500,
      end: i * 2500 + 2200,
      text: `Satır ${i + 1} · İstanbul sanal tablo performans doğrulaması`,
    }));
    setDoc({
      relative: "sentetik-10000.srt",
      format: "SRT",
      encoding: "utf-8",
      sha256: "synthetic-10k",
      cues: generated,
      issues: {},
    });
    setCues(generated);
    setUndoStack([]);
    setRedoStack([]);
    setSelectedIndex(0);
    setStatus("SRT (utf-8) · 10000 satır · sanal tablo hazır");
  }

  async function handleOpenSecondColumn() {
    setBusy(true);
    setStatus("İkinci altyazı dosyası açılıyor…");
    try {
      const selected = filePicker ? await openSelectedSubtitle(fps.trim() || undefined, true) : undefined;
      const opened = selected?.document ?? await openDevelopmentSubtitle(compareRelative);
      setSecondSelectionId(selected?.selectionId);
      setSecondDoc(opened);
      setSecondCues(opened.cues);
      setSecondIndex(0);
      setDualMode(true);
      setStatus(`Çift sütun (Dual Studio) açık: ${opened.relative} (${opened.cues.length} satır)`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  function handleCloseSecondaryInDual() {
    if (!secondDoc) {
      setDualMode(false);
      return;
    }
    const dirty = secondCues !== secondDoc.cues && JSON.stringify(secondCues) !== JSON.stringify(secondDoc.cues);
    if (dirty && !window.confirm("İkincil altyazıda kaydedilmemiş düzenlemeler var. Kapatılsın mı?")) return;
    const closedName = secondDoc.relative;
    setSecondDoc(undefined);
    setSecondSelectionId(undefined);
    setSecondCues([]);
    setSecondIndex(0);
    setSecondReveal(undefined);
    setDualMode(false);
    setAuditTarget("primary");
    setQualityReport(undefined);
    setTurkishProposals([]);
    setStatus(`İkincil altyazı kapatıldı: ${closedName}`);
  }

  function handleClosePrimaryInDual() {
    if (!doc || !secondDoc) return;
    const dirty = cues !== doc.cues && JSON.stringify(cues) !== JSON.stringify(doc.cues);
    if (dirty && !window.confirm("Birincil altyazıda kaydedilmemiş düzenlemeler var. Kapatıp ikincil altyazıyla devam edilsin mi?")) {
      return;
    }
    const closedName = doc.relative;
    resetSyncWorkspace();
    setPreviewVideo(undefined);
    setDoc(secondDoc);
    restoreReviewMarks(secondDoc.sha256, secondCues);
    setSelectionId(secondSelectionId);
    setCues(secondCues);
    setSelectedIndex(secondIndex);
    setReveal(undefined);
    setUndoStack([]);
    setRedoStack([]);
    setConfirmInPlaceSave(false);
    setSecondDoc(undefined);
    setSecondSelectionId(undefined);
    setSecondCues([]);
    setSecondIndex(0);
    setSecondReveal(undefined);
    setDualMode(false);
    setAuditTarget("primary");
    setQualityReport(undefined);
    setTurkishProposals([]);
    setStatus(`Birincil altyazı kapatıldı (${closedName}); ${secondDoc.relative} ile devam ediliyor.`);
  }

  async function handleDualSave() {
    if (!doc || !secondDoc) return;
    setBusy(true);
    setStatus("İki SRT dosyası birlikte kaydediliyor…");
    try {
      const digests = selectionId !== undefined && secondSelectionId !== undefined
        ? await saveSelectedSubtitlePair([
          { selectionId, expectedSha256: doc.sha256, cues },
          { selectionId: secondSelectionId, expectedSha256: secondDoc.sha256, cues: secondCues },
        ])
        : await saveDevelopmentDualSubtitles([
          { relative: doc.relative, expectedSha256: doc.sha256, cues },
          { relative: secondDoc.relative, expectedSha256: secondDoc.sha256, cues: secondCues },
        ]);
      setDoc({ ...doc, sha256: digests[0] ?? doc.sha256, cues });
      setSecondDoc({ ...secondDoc, sha256: digests[1] ?? secondDoc.sha256, cues: secondCues });
      setStatus(filePicker ? "İki SRT dosyası kaydedildi." : "Çift sütun (Dual Studio) atomik olarak kaydedildi.");
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  function reviewChanges(title: string, proposed: SubtitleCue[], category: "read" | "timing", description: string) {
    const items = proposed.flatMap((next, cueIndex): AuditItem[] => {
      const before = cues[cueIndex];
      if (!before) return [];
      const fix = category === "read"
        ? next.text === before.text ? undefined : { kind: "replaceText" as const, newText: next.text }
        : next.start === before.start && next.end === before.end ? undefined
          : { kind: "setTimes" as const, newStart: next.start, newEnd: next.end };
      if (!fix) return [];
      return [reviewItem(cueIndex, category, description, fix)];
    });
    if (items.length) setToolReview({ title, source: cues, items });
    else setStatus("Önizlenecek değişiklik bulunamadı.");
  }

  function reviewItem(cueIndex: number, cat: "read" | "timing", desc: string, fix: AuditItem["fix"]): AuditItem {
    return { id: `tool-${cueIndex}`, cat, catLabel: cat === "read" ? "Okuma & Satır" : "Zamanlama",
      cueIndex, timeText: formatTimestampMs(cues[cueIndex].start), desc, oldPreview: "", nextPreview: "", auto: true, fix };
  }

  async function reviewSubtitleTool(kind: "wrap" | "overlap" | "duration" | "reference") {
    if (!doc) return;
    setBusy(true);
    try {
      if (kind === "wrap") {
        reviewChanges("Satır Bölme Önizlemesi", cues.map((cue) => ({ ...cue, text: smartSubtitleLines(cue.text) })),
          "read", "Uzun satırı anlamı ve biçimi korunacak şekilde böl");
      } else if (kind === "duration") {
        reviewChanges("Okuma Süresi Önizlemesi", suggestedDurations(cues, auditThresholds), "timing",
          "Okuma hızına göre bitişi uzat");
      } else if (kind === "overlap") {
        const result = await suggestDevelopmentOverlaps(cues);
        reviewChanges("Çakışma Önerisi Önizlemesi", result.proposed, "timing", "Çakışmayı gidermek için zamanlamayı değiştir");
      } else {
        const reference = await openSubtitleReference(fps.trim() || undefined);
        const comparison = await compareDevelopmentSubtitles(reference.cues, cues);
        const aligned = comparison.offsetSuggestion;
        const matches = aligned && aligned.onerilenEslesen > aligned.baslangictaEslesen
          ? (await compareDevelopmentSubtitles(reference.cues, cues, aligned.kaymaMs)).matches : comparison.matches;
        const next = cues.slice();
        for (const match of matches) {
          if (match.durum !== "eslesti" || match.guven !== "yuksek" || match.kaynak.length !== 1 || match.hedef.length !== 1) continue;
          const referenceCue = reference.cues[match.kaynak[0]];
          const targetIndex = match.hedef[0];
          if (referenceCue && next[targetIndex]) next[targetIndex] = {
            ...next[targetIndex], start: referenceCue.start, end: referenceCue.end,
          };
        }
        reviewChanges("Referans Zamanlama Önizlemesi", next, "timing", "Zamanları güvenli tekli referans eşleşmesinden al");
      }
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  function reviewSubtitleBlock(join: boolean) {
    const cue = cues[selectedIndex];
    if (!cue) return;
    const following = cues[selectedIndex + 1];
    let replacementCues: SubtitleCue[];
    if (join) {
      if (!following || following.start < cue.start) { setStatus("Hata: Birleştirilecek sonraki altyazı yok."); return; }
      replacementCues = [{ ...cue, end: Math.max(cue.end, following.end), text: `${cue.text}\n${following.text}` }];
    } else {
      if (cue.end - cue.start < 2 || /<[^>]+>|\{\\[^}]+\}/.test(cue.text)) {
        setStatus("Hata: Biçim kodlu veya çok kısa altyazıyı bölmeden önce metni elle ayırın.");
        return;
      }
      const midpoint = cue.text.indexOf("\n") > 0 ? cue.text.indexOf("\n") : Math.floor(cue.text.length / 2);
      const spaces = [...cue.text.matchAll(/\s+/g)].filter((space) =>
        cue.text.slice(0, space.index).trim() && cue.text.slice(space.index).trim());
      spaces.sort((a, b) => Math.abs(a.index - midpoint) - Math.abs(b.index - midpoint));
      if (!spaces[0]) { setStatus("Hata: Altyazıda bölünecek kelime aralığı yok."); return; }
      const left = cue.text.slice(0, spaces[0].index).trim();
      const right = cue.text.slice(spaces[0].index).trim();
      const cut = Math.max(cue.start + 1, Math.min(cue.end - 1, cue.start + Math.round(
        (cue.end - cue.start) * visibleSubtitleText(left).length / (left.length + right.length),
      )));
      replacementCues = [{ ...cue, end: cut, text: left }, { ...cue, start: cut, text: right }];
    }
    const title = join ? "Altyazı Birleştirme Önizlemesi" : "Altyazı Bölme Önizlemesi";
    setToolReview({ title, source: cues, items: [reviewItem(selectedIndex, "read", title, {
      kind: "replaceBlock", removeCount: join ? 2 : 1, replacementCues,
    })] });
  }

  async function handleCompare() {
    if (!doc) return;
    setBusy(true);
    try {
      const sourceDoc = filePicker
        ? await openSubtitleReference(fps.trim() || undefined)
        : await openDevelopmentSubtitle(compareRelative);
      const summary = await compareDevelopmentSubtitles(sourceDoc.cues, cues);
      setComparison(summary);
      setStatus(
        `${sourceDoc.relative} ile karşılaştırma · ${summary.matches.length} küme · ${summary.missingCandidates.length} inceleme adayı`,
      );
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleFpsConvert(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const sourceFps = String(fields.get("sourceFps") ?? "").trim();
    const targetFps = String(fields.get("targetFps") ?? "").trim();
    setBusy(true);
    try {
      const converted = await transformDevelopmentCues(cues, {
        kind: "fpsConvert", sourceFps, targetFps,
      });
      pushCues(converted);
      setStatus(`FPS dönüşümü tamamlandı (${converted.length} satır).`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function applyTiming(transform: SubtitleTransformRequest) {
    setBusy(true);
    try {
      const next = await transformDevelopmentCues(cues, transform);
      pushCues(next);
      setStatus(`Zamanlama güncellendi (${next.length} satır).`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function applyScopedShift(offsetMs: number) {
    if (busy || !doc || !Number.isSafeInteger(offsetMs) || offsetMs === 0) return;
    const first = shiftScope === "all" ? 0 : selectedIndex;
    const last = shiftScope === "selected" ? first + 1 : cues.length;
    const indices = shiftScope === "marked"
      ? [...markedShiftRows].filter((index) => index < cues.length).sort((a, b) => a - b)
      : Array.from({ length: last - first }, (_, offset) => first + offset);
    const subset = indices.map((index) => cues[index]);
    if (!subset.length) return;
    if (subset.some((cue) => cue.start + offsetMs < 0 || !Number.isSafeInteger(cue.end + offsetMs))) {
      setStatus("Kaydırma uygulanmadı: zamanlar negatif veya geçersiz olamaz. Daha küçük bir değer seçin.");
      return;
    }
    setBusy(true);
    try {
      const shifted = await transformDevelopmentCues(subset, { kind: "shift", offsetMs });
      const next = [...cues];
      indices.forEach((index, offset) => { next[index] = shifted[offset]; });
      pushCues(next);
      setStatus(`Zamanlama güncellendi: ${shifted.length} satır ${offsetMs > 0 ? "+" : ""}${offsetMs} ms kaydırıldı.`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  function handleShift(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const offsetMs = Number(new FormData(event.currentTarget).get("offset"));
    if (!Number.isSafeInteger(offsetMs)) {
      setStatus("Kaydırma için tam sayı milisaniye girin.");
      return;
    }
    void applyScopedShift(offsetMs);
  }

  function handleTwoPoints(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const sourceFirst = Number(fields.get("sourceFirst"));
    const targetFirst = Number(fields.get("targetFirst"));
    const sourceLast = Number(fields.get("sourceLast"));
    const targetLast = Number(fields.get("targetLast"));
    if (![sourceFirst, targetFirst, sourceLast, targetLast].every((value) => Number.isSafeInteger(value) && value >= 0)
      || sourceLast <= sourceFirst || targetLast <= targetFirst) {
      setStatus("Her iki ikinci nokta da ilk noktadan sonra olmalı. Zamanları milisaniye olarak girin.");
      return;
    }
    void applyTiming({ kind: "twoPoints", sourceFirst, targetFirst, sourceLast, targetLast });
  }

  const findMatches = useMemo(() => {
    const q = findQuery;
    if (!q) return [] as number[];
    const needle = findCaseSensitive ? q : q.toLocaleLowerCase("tr-TR");
    const isWordChar = (ch: string | undefined) => Boolean(ch && /[\p{L}\p{N}_]/u.test(ch));
    const matches: number[] = [];
    for (let i = 0; i < cues.length; i += 1) {
      const hay = findCaseSensitive ? cues[i].text : cues[i].text.toLocaleLowerCase("tr-TR");
      let pos = 0;
      while (pos <= hay.length) {
        const hit = hay.indexOf(needle, pos);
        if (hit < 0) break;
        if (!findWholeWord || (!isWordChar(hay[hit - 1]) && !isWordChar(hay[hit + needle.length]))) {
          matches.push(i);
          break;
        }
        pos = hit + 1;
      }
    }
    return matches;
  }, [cues, findQuery, findCaseSensitive, findWholeWord]);

  const activeFindPosition = findMatches.indexOf(selectedIndex);

  function jumpFindMatch(direction: 1 | -1) {
    if (findMatches.length === 0) return;
    const targetIdx = direction > 0
      ? (findMatches.find((idx) => idx > selectedIndex) ?? findMatches[0])
      : ([...findMatches].reverse().find((idx) => idx < selectedIndex) ?? findMatches[findMatches.length - 1]);
    setSelectedIndex(targetIdx);
    setReveal({ index: targetIdx });
    if (previewVideo && cues[targetIdx]) {
      setVideoSeekRequest((prev) => ({ seq: (prev?.seq ?? 0) + 1, ms: cues[targetIdx].start }));
    }
  }

  async function handleReplace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const search = String(fields.get("search") ?? "");
    const replacement = String(fields.get("replacement") ?? "");
    setBusy(true);
    try {
      const next = await transformDevelopmentCues(cues, {
        kind: "replace", search, replacement,
        caseSensitive: fields.has("caseSensitive"), wholeWord: fields.has("wholeWord"),
      });
      const changed = next.filter((cue, index) => cue.text !== cues[index]?.text).length;
      if (changed > 0) pushCues(next);
      setStatus(changed > 0 ? `${changed} satır değiştirildi.` : "Eşleşen metin bulunamadı.");
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleTurkishReview() {
    setBusy(true);
    setStatus("Türkçe sözlük denetimi yapılıyor…");
    try {
      const rep = await inspectNativeTurkishSubtitle(cues, doc?.relative ?? relative);
      setTurkishSummary(`Türkçe sözlük denetimi: ${rep.proposals.length} öneri (${cues.length} blok).`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleUnifiedAudit(targetOverride?: "primary" | "secondary") {
    if (!doc) return;
    const isSecondary = (targetOverride ?? auditTarget) === "secondary" && dualMode && Boolean(secondDoc);
    const targetCues = isSecondary ? secondCues : cues;
    const targetLabel = isSecondary && secondDoc ? secondDoc.relative : doc.relative;
    setAuditTarget(isSecondary ? "secondary" : "primary");
    setBusy(true);
    setStatus(`${dualMode && secondDoc ? `${targetLabel} denetleniyor` : "Altyazı denetleniyor"} (zamanlama, okuma, HI, biçim ve TDK sözlük)…`);
    try {
      const [qRes, tRes] = await Promise.allSettled([
        inspectSubtitleQuality(targetCues),
        inspectNativeTurkishSubtitle(targetCues),
      ]);
      const qList = qRes.status === "fulfilled" ? qRes.value : [];
      const tList = tRes.status === "fulfilled" ? tRes.value.proposals : [];
      setQualityReport({ cues: targetCues, findings: qList });
      setTurkishProposals(tList);
      setTurkishProposalCues(targetCues);
      setAuditOpen(true);
      const total = runUnifiedSubtitleAudit(targetCues, auditThresholds, qList, tList).length;
      const prefix = dualMode && secondDoc ? `[${isSecondary ? "2. Altyazı" : "1. Altyazı"}] ` : "";
      const unavailable = [qRes.status === "rejected" && "kalite", tRes.status === "rejected" && "TDK"].filter(Boolean);
      setStatus(unavailable.length
        ? `${prefix}Denetim kısmen tamamlandı: ${total} bulgu. ${unavailable.join(" ve ")} denetimi çalıştırılamadı.`
        : total === 0
          ? `${prefix}Denetim tamamlandı: bulgu bulunamadı.`
          : `${prefix}Denetim tamamlandı: ${total} bulgu kategorilere ayrıldı.`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  function handleApplyAuditFixes(selectedItems: AuditItem[]) {
    if (selectedItems.length === 0) return;
    const isSecondary = dualMode && Boolean(secondDoc) && auditTarget === "secondary";
    const sourceCues = isSecondary ? secondCues : cues;
    const { nextCues, appliedCount, deletedCount } = applyAuditFixesToCues(sourceCues, selectedItems);
    if (appliedCount === 0) return;
    if (isSecondary) {
      setSecondCues(nextCues);
      setSecondIndex((prev) => Math.min(prev, Math.max(0, nextCues.length - 1)));
    } else {
      pushCues(nextCues);
      setSelectedIndex((prev) => Math.min(prev, Math.max(0, nextCues.length - 1)));
    }
    const fixedIndices = new Set(selectedItems.map((it) => it.cueIndex));
    if (nextCues.length === sourceCues.length) {
      setQualityReport((prev) =>
        prev && prev.cues === sourceCues
          ? {
              ...prev,
              cues: nextCues,
              findings: prev.findings.filter((f) => !fixedIndices.has(f.hedefSatirlari[0])),
            }
          : prev,
      );
      if (turkishProposalCues === sourceCues) {
        setTurkishProposalCues(nextCues);
      }
    } else {
      // Rows were deleted/merged; remap surviving finding indices when only single deletions occurred
      const hasReplaceBlock = selectedItems.some((it) => it.fix?.kind === "replaceBlock");
      if (!hasReplaceBlock) {
        const deletedIndices = new Set(
          selectedItems.filter((it) => it.fix?.kind === "deleteCue").map((it) => it.cueIndex),
        );
        const remap = (idx: number): number | undefined => {
          if (deletedIndices.has(idx)) return undefined;
          let shift = 0;
          for (const d of deletedIndices) {
            if (d < idx) shift += 1;
          }
          return idx - shift;
        };
        setQualityReport((prev) =>
          prev && prev.cues === sourceCues
            ? {
                ...prev,
                cues: nextCues,
                findings: prev.findings.flatMap((f) => {
                  if (fixedIndices.has(f.hedefSatirlari[0])) return [];
                  const mapped = f.hedefSatirlari.map(remap).filter((n): n is number => n !== undefined);
                  return mapped.length > 0 ? [{ ...f, hedefSatirlari: mapped }] : [];
                }),
              }
            : prev,
        );
        if (turkishProposalCues === sourceCues) {
          setTurkishProposalCues(nextCues);
          setTurkishProposals((prev) =>
            prev.flatMap((p) => {
              const nextIdx = remap(p.cue);
              return nextIdx !== undefined ? [{ ...p, cue: nextIdx }] : [];
            }),
          );
        }
      } else {
        setQualityReport(undefined);
        setTurkishProposals([]);
      }
    }
    const suffix = isSecondary ? " (2. Altyazı)" : "";
    setStatus(
      deletedCount > 0
        ? `${appliedCount} düzeltme uygulandı (${deletedCount} satır silindi).${suffix}`
        : `${appliedCount} düzeltme uygulandı.${suffix}`,
    );
  }

  const activeAuditCues = dualMode && secondDoc && auditTarget === "secondary" ? secondCues : cues;
  const unifiedAuditItems = useMemo(
    () =>
      auditOpen
        ? runUnifiedSubtitleAudit(
            activeAuditCues,
            auditThresholds,
            qualityReport?.cues === activeAuditCues ? qualityReport.findings : [],
            turkishProposalCues === activeAuditCues ? turkishProposals : [],
          )
        : [],
    [auditOpen, activeAuditCues, auditThresholds, qualityReport, turkishProposalCues, turkishProposals],
  );

  async function handleWaveform() {
    setBusy(true);
    try {
      const wf = await extractDevelopmentWaveform(videoRelative, 300);
      setWaveformInfo(`Ses dalga formu: ${wf.durationMs} ms · ${wf.peaks.length} örnek dilimi`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleWaveformTools() {
    setBusy(true);
    try {
      await selectWaveformTools();
      setStatus("FFmpeg ve FFprobe doğrulandı.");
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleSelectedWaveform(usePreview = false) {
    const token = usePreview ? previewVideo?.token : undefined;
    if (usePreview && !token) return;
    setBusy(true);
    setStatus("Ses dalga formu çıkarılıyor…");
    try {
      const next = await extractSelectedWaveform(token, waveformBins, token ? previewAudioOrdinal : undefined);
      setWaveform(next);
      setWaveformLinked(Boolean(token));
      setWaveformPosition(token ? Math.min(videoPosition, next.durationMs) : 0);
      setStatus("Ses dalga formu hazır.");
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handlePlaceBoundary(boundary: "start" | "end") {
    if (!waveform || !activeCue) return;
    setBusy(true);
    try {
      const changed = await placeWaveformBoundary(activeCue, boundary, waveformLinked && previewVideo ? Math.min(videoPosition, waveform.durationMs) : waveformPosition, waveform.durationMs);
      pushCues(cues.map((cue, index) => index === selectedIndex ? changed : cue));
      setStatus(`${selectedIndex + 1}. satırın zamanlaması güncellendi.`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleSeasonAudit() {
    setBusy(true);
    try {
      const res = filePicker ? await auditSelectedSubtitleSeason() : await auditDevelopmentSeason();
      setSeasonSummary(
        `Sezon denetimi: ${res.summary.episodes} bölüm · ${res.summary.trSubtitles} Türkçe · ${res.summary.qualityIssues} kalite bulgusu`,
      );
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  const [outputEncoding, setOutputEncoding] = useState<SubtitleOutputEncoding | "">("");
  useEffect(() => {
    setOutputEncoding("");
  }, [selectionId, doc?.relative]);

  async function saveEncodedCopy() {
    if (!doc || selectionId === undefined || busy) return;
    setBusy(true);
    try {
      const saved = await writeSelectedSubtitle(selectionId, doc.sha256, cues, undefined, outputEncoding || undefined);
      setStatus(`Kodlanmış SRT kopyası kaydedildi: ${saved}`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveVersioned() {
    if (!doc) return;
    setBusy(true);
    setStatus("Sürümlü SRT kopyası kaydediliyor…");
    try {
      const saved = selectionId === undefined
        ? await saveDevelopmentSubtitleVersioned(doc.relative, doc.sha256, cues)
        : await writeSelectedSubtitle(selectionId, doc.sha256, cues, undefined, outputEncoding || undefined);
      setStatus(`Sürümlü SRT kaydedildi: ${saved}`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleExport(ext: SubtitleExportFormat) {
    if (!doc) return;
    setBusy(true);
    setStatus(`Altyazı ${ext.toUpperCase()} biçiminde dışa aktarılıyor…`);
    const stem = doc.relative.replace(/\.[^./\\]+$/, "");
    const target = `${stem}.disaktarilmis.${ext}`;
    try {
      const out = selectionId === undefined
        ? await exportDevelopmentSubtitle(doc.relative, target, cues)
        : await writeSelectedSubtitle(selectionId, doc.sha256, cues, ext);
      setStatus(`Dışa aktarıldı: ${out}`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  function handleInlineCueEdit(index: number, nextText: string) {
    const updated = cues.map((c, idx) => (idx === index ? { ...c, text: nextText } : c));
    pushCues(updated);
    setStatus(`Satır ${index + 1} güncellendi.`);
  }

  async function handlePickPreviewVideo(pairing = false) {
    setBusy(true);
    setStatus("Video önizlemesi hazırlanıyor…");
    try {
      const nextVideo = await selectStudioPreviewVideo(selectionId, pairing ? true : undefined);
      previewSeekTicketRef.current += 1;
      setVideoSeekRequest(undefined);
      setVideoPosition(0);
      setWaveformLinked(false);
      setSingleSyncResult(undefined);
      setPreviewVideo(nextVideo);
      if (nextVideo.videoFps && !doc?.fps) setFps(nextVideo.videoFps);
      setStatus(`Önizleme videosu hazır: ${nextVideo.fileName}`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleFallbackTranscodePreview(token: string) {
    setBusy(true);
    setStatus("Sistem kodeği bu akışı doğrudan çözemedi, hızlı H.264 penceresi hazırlanıyor…");
    try {
      const nextVideo = await transcodeStudioPreviewVideo(token);
      setPreviewVideo(nextVideo);
      setStatus(`Önizleme hazır: ${nextVideo.fileName}`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleSeekPreviewWindow(token: string, startMs: number) {
    const ticket = ++previewSeekTicketRef.current;
    try {
      const nextVideo = await seekStudioPreviewVideo(token, Math.max(0, Math.round(startMs)));
      if (previewSeekTicketRef.current !== ticket) return;
      setPreviewVideo(nextVideo);
    } catch (error) {
      if (previewSeekTicketRef.current !== ticket) return;
      setStatus(`Hata: ${extractError(error)}`);
    }
  }

  async function handleApplyProposalDecisions() {
    if (turkishProposals.length === 0 || turkishProposalCues !== cues) return;
    setBusy(true);
    try {
      const next = await applyNativeTurkishProposals(cues, turkishProposals);
      const changed = next.filter((c, i) => c.text !== cues[i]?.text).length;
      if (changed > 0) {
        pushCues(next);
        setTurkishProposals([]);
        setStatus(`${changed} satırda sözlük/yazım düzeltmesi uygulandı.`);
      } else {
        setStatus("Uygulanacak kabul edilmiş veya otomatik öneri yok.");
      }
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleWordDiagnose() {
    setBusy(true);
    try {
      const diag = await diagnoseWordSubtitleConnection();
      setWordDiagnosis(diag);
      setStatus(diag.status);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleWordInspect() {
    if (!doc) return;
    setBusy(true);
    setStatus("Microsoft Word yazım denetimi çalıştırılıyor…");
    try {
      const findings = await inspectWordSubtitleCues(cues);
      setTurkishProposals(findings);
      setTurkishProposalCues(cues);
      setTurkishSummary(`Microsoft Word yazım denetimi: ${findings.length} öneri (kaynak SRT değiştirilmedi).`);
      setStatus(`Word denetimi tamamlandı (${findings.length} kayıt).`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleOpenTranslationModal() {
    setAuxTab((cur) => (cur === "ceviri" ? "" : "ceviri"));
    try {
      const st = await getTranslationSessionStatus();
      setTranslationStatus(st);
    } catch {
      // Keep local default if unavailable in mocked unit test
    }
  }

  async function handlePreviewTranslateSelectedCue() {
    if (!doc || !cues[selectedIndex]) return;
    if (!translationStatus.active) {
      setTranslationModalOpen(true);
      return;
    }
    const targetIdx = selectedIndex;
    setTranslateBusy(true);
    setStatus(`${targetIdx + 1}. satır çevriliyor…`);
    try {
      const next = await translateSubtitleCuesSession(cues, [targetIdx], translateTargetLang);
      const translated = next[targetIdx]?.text ?? "";
      setTranslatedDrafts((cur) => ({ ...cur, [targetIdx]: translated }));
      setStatus(`${targetIdx + 1}. satır çevrildi ve hafızaya alındı.`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setTranslateBusy(false);
    }
  }

  function handleApplyTranslatedCue() {
    const entries = Object.entries(translatedDrafts)
      .map(([k, v]) => [Number(k), v] as const)
      .filter(([idx, v]) => !Number.isNaN(idx) && Boolean(cues[idx]) && v.trim().length > 0);
    if (!doc || entries.length === 0) return;
    const draftMap = new Map<number, string>(entries);
    const nextCues = cues.map((c, i) => (draftMap.has(i) ? { ...c, text: draftMap.get(i)! } : c));
    pushCues(nextCues);
    setTranslatedDrafts({});
    setStatus(
      entries.length === 1
        ? `${entries[0][0] + 1}. satıra çeviri uygulandı.`
        : `${entries.length} satıra çeviri uygulandı.`,
    );
  }

  async function handleTranslateSelectedCue() {
    if (!doc || !cues[selectedIndex]) return;
    setBusy(true);
    setStatus("Seçili satır çevriliyor…");
    try {
      const next = await translateSubtitleCuesSession(cues, [selectedIndex], translateTargetLang);
      pushCues(next);
      setStatus(`${selectedIndex + 1}. satır oturum çeviri sağlayıcısıyla çevrildi.`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleSingleAutoSync(usePreview = false) {
    const token = usePreview ? previewVideo?.token : undefined;
    if (!doc || (usePreview && !token)) return;
    setSingleSyncResult(undefined);
    setBusy(true);
    setStatus("Video konuşma etkinliği çıkarılıyor ve senkron analiz ediliyor…");
    try {
      const res = await analyzeSelectedAutoSync(cues, token);
      setSingleSyncResult(res);
      setStatus(
        `${res.videoName} · Durum: ${res.state}${res.offsetMs != null ? ` (${res.offsetMs >= 0 ? "+" : ""}${res.offsetMs} ms)` : ""}`,
      );
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  function handleApplySingleSyncProposal() {
    if (!singleSyncResult?.proposedCues) return;
    pushCues(singleSyncResult.proposedCues);
    setSingleSyncResult(undefined);
    setStatus("Otomatik senkron önerisi tabloya uygulandı (Geri al ile geri alınabilir).");
  }

  async function handleBatchAutoSync() {
    setBusy(true);
    setStatus("Klasördeki video ve SRT çiftleri otomatik senkron için analiz ediliyor…");
    try {
      const rep = await analyzeBatchAutoSync();
      setBatchSelection(rep.items.filter((item) => item.stagedName).map((item) => item.subtitleName));
      setBatchSyncReport(rep);
      setStatus(
        `${rep.folder}: ${rep.items.length} altyazı incelendi · ${rep.readyCount} tanesi kayda uygun (.MediAsist.oneri.srt hazırlandı).`,
      );
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handlePublishBatchAutoSync() {
    setBusy(true);
    try {
      const published = await publishBatchAutoSync(batchSelection);
      if (batchSyncReport) {
        const remaining = batchSyncReport.items.filter((item) => !batchSelection.includes(item.subtitleName));
        const readyCount = remaining.filter((item) => item.stagedName).length;
        setBatchSyncReport(readyCount > 0 ? { ...batchSyncReport, items: remaining, readyCount } : undefined);
        setBatchSelection([]);
      }
      setStatus(`${published.length} senkron altyazı yayınlandı: ${published.join(", ")}`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function preloadOpenSubtitlesEpisodes(
    episodes: Array<{ code: string; query: string; videoName: string }>,
    tmdbId: number | undefined,
    kind: "Dizi" | "Film",
    lang: string,
    token: number,
    skipCode?: string,
  ) {
    const queue = episodes.filter((ep) => ep.code !== skipCode);
    let done = skipCode ? 1 : 0;
    const total = episodes.length;
    if (osScanTokenRef.current !== token) return;
    setOsPreloadProgress({ done, total });
    if (queue.length === 0) {
      setOsPreloadProgress(null);
      return;
    }

    let cursor = 0;
    const workerCount = Math.min(2, queue.length);
    const workers = Array.from({ length: workerCount }, async () => {
      while (cursor < queue.length) {
        if (osScanTokenRef.current !== token) return;
        const ep = queue[cursor++];
        const epMatch = ep.query.match(/\bS(\d{1,2})E(\d{1,3})\b/i);
        const seasonNumber = epMatch ? Number(epMatch[1]) : undefined;
        const episodeNumber = epMatch ? Number(epMatch[2]) : undefined;
        const rawClean = ep.query.replace(/\s+S\d{1,2}E\d{1,3}\b/i, "").trim();
        const tmdbQuery = rawClean
          .replace(/\(\s*(?:19|20)\d{2}\s*\)/g, "")
          .replace(/\s+(?:19|20)\d{2}\s*$/, "")
          .trim() || rawClean;
        const searchText = tmdbId !== undefined && epMatch ? tmdbQuery : ep.query;
        try {
          const rows = await searchOpenSubtitles(searchText, lang, {
            ...(tmdbId !== undefined ? { tmdbId } : {}),
            mediaType: kind === "Dizi" ? "tv" : "movie",
            ...(seasonNumber !== undefined ? { seasonNumber } : {}),
            ...(episodeNumber !== undefined ? { episodeNumber } : {}),
          });
          if (osScanTokenRef.current !== token) return;
          setOsEpisodeResults((prev) => ({ ...prev, [ep.code]: rows }));
          if (osActiveEpisodeRef.current === ep.code) {
            setOsSelectedId(undefined);
            setOsResults(rows);
            setOsNotice(
              rows.length === 0
                ? `"${ep.query}" için sonuç bulunamadı.`
                : `${ep.query} · ${rows.length} sonuç bulundu.`,
            );
          }
        } catch {
          // Keep episode uncached on transient failure so clicking it can retry.
        } finally {
          done += 1;
          if (osScanTokenRef.current === token) {
            setOsPreloadProgress({ done, total });
          }
        }
      }
    });

    await Promise.all(workers);
    if (osScanTokenRef.current === token) {
      setOsPreloadProgress(null);
    }
  }

  async function runOpenSubtitlesSearch(
    rawQuery: string,
    preferSeries?: boolean,
    reusePoster?: { tmdbId?: number; kind: "Dizi" | "Film" },
    episodesToPreload?: Array<{ code: string; query: string; videoName: string }>,
    langOverride?: string,
  ) {
    const q = rawQuery.trim();
    if (!q) return;
    const activeLang = langOverride ?? osLang;
    const isPreloadStart = Boolean(episodesToPreload && episodesToPreload.length > 1);
    const token = isPreloadStart || !reusePoster ? ++osScanTokenRef.current : osScanTokenRef.current;
    if (isPreloadStart) {
      setOsEpisodeResults({});
      setOsPreloadProgress({ done: 0, total: episodesToPreload!.length });
    } else if (!reusePoster) {
      setOsPreloadProgress(null);
    }
    setOsBusy(true);
    setOsSelectedId(undefined);
    setOsNotice(`${q} için altyazı aranıyor…`);
    const epMatch = q.match(/\bS(\d{1,2})E(\d{1,3})\b/i);
    const epCode = epMatch ? `S${epMatch[1].padStart(2, "0")}E${epMatch[2].padStart(2, "0")}`.toUpperCase() : undefined;
    const seasonNumber = epMatch ? Number(epMatch[1]) : undefined;
    const episodeNumber = epMatch ? Number(epMatch[2]) : undefined;
    const looksSeries = preferSeries ?? Boolean(epMatch);
    const primaryKind: "Dizi" | "Film" = looksSeries ? "Dizi" : "Film";
    const secondaryKind: "Dizi" | "Film" = looksSeries ? "Film" : "Dizi";
    const rawClean = q.replace(/\s+S\d{1,2}E\d{1,3}\b/i, "").trim();
    const yearMatch = rawClean.match(/\(\s*((?:19|20)\d{2})\s*\)|\b((?:19|20)\d{2})\s*$/);
    const tmdbYear = yearMatch ? (yearMatch[1] || yearMatch[2]) : undefined;
    const tmdbQuery = rawClean
      .replace(/\(\s*(?:19|20)\d{2}\s*\)/g, "")
      .replace(/\s+(?:19|20)\d{2}\s*$/, "")
      .trim() || rawClean;

    let resolvedTmdbId: number | undefined = reusePoster?.tmdbId;
    let resolvedKind: "Dizi" | "Film" = reusePoster?.kind ?? primaryKind;

    if (!reusePoster?.tmdbId) {
      try {
        let kind: "Dizi" | "Film" = primaryKind;
        let list = await searchTmdbPosters(tmdbQuery, primaryKind, tmdbYear);
        if (list.length === 0) {
          list = await searchTmdbPosters(tmdbQuery, secondaryKind, tmdbYear);
          kind = secondaryKind;
        }
        if (list.length === 0 && tmdbYear) {
          list = await searchTmdbPosters(tmdbQuery, primaryKind);
          kind = primaryKind;
        }
        const first = list[0];
        if (!first) {
          setOsPoster(undefined);
        } else {
          resolvedTmdbId = first.id;
          resolvedKind = kind;
          let image: string | undefined;
          if (first.posterPath) {
            try {
              image = await fetchTmdbPosterPreview(first.posterPath);
            } catch {
              image = undefined;
            }
          }
          setOsPoster({
            tmdbId: first.id,
            title: first.title,
            originalTitle: first.originalTitle ?? undefined,
            year: first.year,
            kind,
            overview: first.overview,
            image,
          });
          void enrichPosterMetadata({
            provider: "tmdb",
            providerId: first.id,
            kind,
            overview: first.overview,
          })
            .then((meta) => {
              if (!meta) return;
              setOsPoster((cur) => (
                cur && cur.title === first.title
                  ? {
                    ...cur,
                    ...(meta.imdbId ? { imdbId: meta.imdbId } : {}),
                    ...(meta.imdbRating ? { imdbRating: meta.imdbRating } : {}),
                    ...(meta.mediaLabel ? { mediaLabel: meta.mediaLabel } : {}),
                    ...(meta.genres ? { genres: meta.genres } : {}),
                    ...(meta.network ? { network: meta.network } : {}),
                    ...(meta.tmdbRating ? { tmdbRating: meta.tmdbRating } : {}),
                    ...(!cur.overview && meta.translatedOverview ? { overview: meta.translatedOverview } : {}),
                  }
                  : cur
              ));
            })
            .catch(() => {});
        }
      } catch {
        setOsPoster(undefined);
      }
    }

    try {
      const searchText = resolvedTmdbId !== undefined && epMatch ? tmdbQuery : q;
      const rows = await searchOpenSubtitles(searchText, activeLang, {
        ...(resolvedTmdbId !== undefined ? { tmdbId: resolvedTmdbId } : {}),
        mediaType: resolvedKind === "Dizi" ? "tv" : "movie",
        ...(seasonNumber !== undefined ? { seasonNumber } : {}),
        ...(episodeNumber !== undefined ? { episodeNumber } : {}),
      });
      if (osScanTokenRef.current !== token) return;
      if (epCode) {
        setOsEpisodeResults((prev) => ({ ...prev, [epCode]: rows }));
      }
      setOsResults(rows);
      setOsNotice(rows.length === 0 ? `"${q}" için sonuç bulunamadı.` : `${q} · ${rows.length} sonuç bulundu.`);
      if (isPreloadStart && episodesToPreload) {
        void preloadOpenSubtitlesEpisodes(episodesToPreload, resolvedTmdbId, resolvedKind, activeLang, token, epCode);
      }
    } catch (err) {
      if (osScanTokenRef.current === token) {
        setOsNotice(typeof err === "object" && err && "message" in err ? String(err.message) : "Arama başarısız.");
        if (isPreloadStart) setOsPreloadProgress(null);
      }
    } finally {
      setOsBusy(false);
    }
  }

  async function handlePreviewPairing(
    pickNewFolder: boolean,
    nextManual = pairManualMap,
    renameVideoOverride?: boolean,
    flags = { preserveLanguage: pairKeepLang, preserveForced: pairKeepForced, preserveSdh: pairKeepSdh },
    clearSources = false,
    replaceFindQuery = false,
  ) {
    setBusy(true);
    try {
      const preview = await previewSelectedSubtitlePairing({
        pickNewFolder,
        clearSources,
        ...flags,
        renameVideo: renameVideoOverride ?? pairRenameVideo,
        manualOverrides: !pickNewFolder && Object.keys(nextManual).length > 0 ? nextManual : undefined,
      });
      setPairingPreview(clearSources ? undefined : preview);
      if (clearSources || preview.videos.length === 0) {
        setPairSelectedVideo("");
        setPairPreviewVideo(undefined);
        if (clearSources) {
          osScanTokenRef.current += 1;
          setOsQuery("");
          setOsResults([]);
          setOsPoster(undefined);
          setOsEpisodes([]);
          setOsActiveEpisode("");
          setOsEpisodeResults({});
          setOsPreloadProgress(null);
          setOsNotice(undefined);
        }
      } else {
        setPairSelectedVideo((cur) => (cur && preview.videos.includes(cur) ? cur : preview.videos[0]));
        const eps = deriveOpenSubtitlesEpisodes(preview.videos);
        const suggested = eps.length > 0 ? eps[0].query : deriveOpenSubtitlesQuery(preview.videos);
        if (studioTab === "Altyazı Bul") {
          setOsEpisodes(eps);
          setOsActiveEpisode(eps[0]?.code ?? "");
        }
        if (suggested) {
          setOsQuery((cur) => (replaceFindQuery || !cur.trim() ? suggested : cur));
          if (studioTab === "Altyazı Bul") {
            const hasEpisodePattern = eps.length > 0 || preview.videos.some((v) => /S\d{1,2}E\d{1,3}/i.test(v));
            void runOpenSubtitlesSearch(suggested, hasEpisodePattern, undefined, eps.length > 1 ? eps : undefined);
          }
        }
      }
      if (pickNewFolder || clearSources) {
        setPairFilter("all");
        setPairManualMap({});
      }
      setStatus(clearSources ? "Eşleştirme listesi temizlendi." : `${preview.folder}: ${preview.readyMoves} uygulanabilir eşleştirme.`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleBatchInsertText() {
    if (!batchInsertText.trim()) {
      setStatus("Eklenecek metin veya imza boş olamaz.");
      return;
    }
    let startMs: number | undefined;
    let endMs: number | undefined;
    if (batchInsertPos === "custom") {
      const s = parseTimestampMs(batchInsertStart);
      const e = parseTimestampMs(batchInsertEnd);
      if (s === null || e === null || e <= s) {
        setStatus("Özel zaman aralığı geçersiz (ör. 00:00:01,000 → 00:00:04,000).");
        return;
      }
      startMs = s;
      endMs = e;
    }
    setBusy(true);
    setStatus("Klasördeki tüm SRT dosyalarına metin ekleniyor…");
    try {
      const res = await batchInsertTextToSelectedSrts({
        text: batchInsertText.trim(),
        position: batchInsertPos,
        startMs,
        endMs,
        inPlace: batchInsertInPlace,
      });
      setStatus(
        `${res.folder}: ${res.updatedCount} SRT dosyasına metin eklendi${res.skippedCount > 0 ? ` (${res.skippedCount} atlandı)` : ""}.`,
      );
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleAddPairingSources(dropId?: number) {
    setBusy(true);
    try {
      const replaceInFindTab = studioTab === "Altyazı Bul";
      if (replaceInFindTab && dropId !== undefined && pairingPreview) {
        await previewSelectedSubtitlePairing({
          pickNewFolder: false,
          clearSources: true,
          preserveLanguage: pairKeepLang,
          preserveForced: pairKeepForced,
          preserveSdh: pairKeepSdh,
          renameVideo: pairRenameVideo,
        });
      }
      await addSubtitlePairingSources(dropId);
      if (replaceInFindTab) {
        osScanTokenRef.current += 1;
        setOsPoster(undefined);
        setOsResults([]);
        setOsSelectedId(undefined);
        setOsEpisodes([]);
        setOsActiveEpisode("");
        setOsEpisodeResults({});
        setOsPreloadProgress(null);
        setOsNotice(undefined);
      }
      setPairingNotice(undefined);
      setPairFilter("all");
      await handlePreviewPairing(false, pairManualMap, undefined, undefined, false, replaceInFindTab);
    } catch (error) {
      const message = extractError(error);
      // Closing the Windows chooser is not a failed operation; keep the current plan.
      if (message !== "Seçim iptal edildi.") setStatus(`Hata: ${message}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleApplyPairing() {
    setPairingNotice(undefined);
    setBusy(true);
    setStatus("Video ve altyazı adları eşleştirilip yeniden adlandırılıyor…");
    try {
      const result = await applySelectedSubtitlePairing({
        preserveLanguage: pairKeepLang,
        preserveForced: pairKeepForced,
        preserveSdh: pairKeepSdh,
        renameVideo: pairRenameVideo,
        manualOverrides: Object.keys(pairManualMap).length > 0 ? pairManualMap : undefined,
      });
      setPairManualMap({});
      await handlePreviewPairing(false, {});
      const notes = [
        `Eşleştirme tamamlandı. ${result.moved} dosyaya değişiklik uygulandı.`,
        result.journalsLeft > 0 && `${result.journalsLeft} işlem günlüğü silinemedi.`,
        result.extractsLeft > 0 && `${result.extractsLeft} geçici klasör içerik barındırdığı veya silinemediği için kaldı.`,
      ].filter(Boolean);
      setPairingNotice(notes.join(" "));
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveDraft() {
    if (!doc) return;
    setBusy(true);
    setStatus("Taslak oturum kaydediliyor…");
    try {
      const savedName = await saveStudioDraftSession({
        sourceName: doc.relative,
        expectedSha256: doc.sha256,
        selectedIndex,
        cues,
        proposals: turkishProposals,
      });
      setStatus(`Taslak oturum kaydedildi: ${savedName}`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleLoadDraft() {
    if (!confirmDiscardEdits()) return;
    setBusy(true);
    try {
      const loaded = await loadStudioDraftSession(doc?.sha256);
      if (!doc) {
        setDoc({
          relative: loaded.sourceName,
          format: "SRT",
          encoding: "utf-8",
          sha256: loaded.expectedSha256,
          cues: loaded.cues,
          issues: {},
        });
      }
      setSingleSyncResult(undefined);
      pushCues(loaded.cues);
      setSelectedIndex(loaded.selectedIndex);
      setTurkishProposals(loaded.proposals);
      setTurkishProposalCues(loaded.cues);
      setStatus(`Taslak oturum yüklendi: ${loaded.sourceName} (${loaded.cues.length} satır).`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleEmbedDirectToMkv() {
    if (!doc || selectionId === undefined || !embeddedMkvTarget) return;
    setBusy(true);
    setStatus(`Altyazı MKV içine gömülüyor: ${embeddedMkvTarget}…`);
    try {
      const result = await embedStudioSubtitleToMkv(selectionId, cues);
      setDoc({ ...doc, sha256: result.sha256, cues });
      markSource.current = result.sha256;
      const fileName = result.outputPath.split(/[\\/]/).pop() ?? result.outputPath;
      setStatus(
        result.replacedInPlace
          ? `Altyazı MKV içine gömüldü ve güncellendi: ${fileName}`
          : `Düzeltilmiş MKV kaydedildi: ${result.outputPath}`,
      );
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveInPlaceConfirmed() {
    if (!doc || selectionId === undefined) return;
    setBusy(true);
    try {
      const saved = await saveSelectedSubtitleInPlace(selectionId, doc.sha256, cues, true, outputEncoding || undefined);
      setDoc({ ...doc, encoding: outputEncoding || doc.encoding, sha256: saved.sha256, cues });
      markSource.current = saved.sha256;
      try {
        const indices = cues.flatMap((cue, index) => markedForReview.has(cue) ? [index] : []);
        if (indices.length) localStorage.setItem(`mediasist.subtitle.marks.${saved.sha256}`, JSON.stringify(indices));
      } catch { /* The SRT is already saved. */ }
      setOutputEncoding("");
      setConfirmInPlaceSave(false);
      setStatus(`Kaynak SRT yerinde güncellendi: ${saved.fileName}`);
    } catch (error) {
      setStatus(`Hata: ${extractError(error)}`);
    } finally {
      setBusy(false);
    }
  }

  const activeCue = cues[selectedIndex];
  const findings = qualityReport?.cues === cues ? qualityReport.findings : undefined;
  const qualityStart = qualityPage * QUALITY_PAGE_SIZE;

  const shortcutsRef = useRef<{
    undo: () => void;
    redo: () => void;
    save: () => void;
    audit: () => void;
    deleteSelected: () => void;
    copySelected: () => void;
    focusFind: () => void;
    jumpRow: (index: number) => void;
    cueCount: number;
    selectedIdx: number;
  }>({
    undo: () => {},
    redo: () => {},
    save: () => {},
    audit: () => {},
    deleteSelected: () => {},
    copySelected: () => {},
    focusFind: () => {},
    jumpRow: () => {},
    cueCount: 0,
    selectedIdx: 0,
  });
  shortcutsRef.current = {
    undo: handleUndo,
    redo: handleRedo,
    save: () => {
      if (busy || !doc) return;
      if (filePicker && doc.format === "SRT" && selectionId !== undefined) setConfirmInPlaceSave(true);
      else void handleSaveVersioned();
    },
    audit: () => { if (!busy && doc) { setStudioTab("Düzenleme"); void handleUnifiedAudit(); } },
    deleteSelected: () => {
      if (busy || !doc || cues.length <= 1 || !activeCue || (filePicker && studioTab !== "Düzenleme")) return;
      const removedNo = selectedIndex + 1;
      const nextCues = cues.filter((_, i) => i !== selectedIndex);
      const nextIndex = Math.min(selectedIndex, nextCues.length - 1);
      pushCues(nextCues);
      setSelectedIndex(nextIndex);
      setReveal({ index: nextIndex });
      setStatus(`Satır #${removedNo} silindi.`);
    },
    copySelected: () => {
      if (activeCue?.text && navigator.clipboard?.writeText) {
        void navigator.clipboard.writeText(activeCue.text).catch(() => {});
      }
    },
    focusFind: () => {
      setStudioTab("Düzenleme");
      setAuxTab("bul");
      window.setTimeout(() => {
        const input = document.querySelector<HTMLInputElement>(".studio-aux-pane input[name='search']");
        input?.focus();
        input?.select();
      }, 20);
    },
    jumpRow: (idx: number) => {
      if (cues.length === 0) return;
      const clamped = Math.max(0, Math.min(cues.length - 1, idx));
      setSelectedIndex(clamped);
      setReveal({ index: clamped });
      if (previewVideo && cues[clamped]) {
        requestVideoSeek(cues[clamped].start, studioTab === "Düzenleme");
      }
    },
    cueCount: cues.length,
    selectedIdx: selectedIndex,
  };

  useEffect(() => {
    if (!active || !doc) return;
    const onGlobalKeyDown = (e: KeyboardEvent) => {
      if (e.defaultPrevented) return;
      const target = e.target as HTMLElement | null;
      const inEditable = Boolean(
        target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable),
      );
      const mod = e.ctrlKey || e.metaKey;
      const key = e.key.toLowerCase();

      if (mod && key === "s") {
        e.preventDefault();
        shortcutsRef.current.save();
        return;
      }
      if (mod && key === "f") {
        e.preventDefault();
        shortcutsRef.current.focusFind();
        return;
      }
      if (mod && key === "i") {
        e.preventDefault();
        shortcutsRef.current.audit();
        return;
      }
      if (inEditable) return;
      if (mod && key === "z" && !e.shiftKey) {
        e.preventDefault();
        shortcutsRef.current.undo();
      } else if ((mod && key === "y") || (mod && e.shiftKey && key === "z")) {
        e.preventDefault();
        shortcutsRef.current.redo();
      } else if (mod && key === "c") {
        const sel = window.getSelection()?.toString();
        if (!sel) {
          e.preventDefault();
          shortcutsRef.current.copySelected();
        }
      } else if (e.key === "Delete" && !mod && !e.altKey) {
        e.preventDefault();
        shortcutsRef.current.deleteSelected();
      } else if (e.key === "Enter" && !mod && !e.altKey && target?.tagName !== "BUTTON" && target?.tagName !== "SUMMARY") {
        const editor = document.querySelector<HTMLTextAreaElement>(".studio-cue-text-field textarea");
        if (editor) {
          e.preventDefault();
          editor.focus();
          editor.select();
        }
      } else if (e.key === "Home" && !e.altKey) {
        e.preventDefault();
        shortcutsRef.current.jumpRow(0);
      } else if (e.key === "End" && !e.altKey) {
        e.preventDefault();
        shortcutsRef.current.jumpRow(shortcutsRef.current.cueCount - 1);
      } else if (e.key === "PageUp" && !e.altKey) {
        e.preventDefault();
        shortcutsRef.current.jumpRow(shortcutsRef.current.selectedIdx - 10);
      } else if (e.key === "PageDown" && !e.altKey) {
        e.preventDefault();
        shortcutsRef.current.jumpRow(shortcutsRef.current.selectedIdx + 10);
      }
    };
    window.addEventListener("keydown", onGlobalKeyDown);
    return () => window.removeEventListener("keydown", onGlobalKeyDown);
  }, [active, Boolean(doc)]);

  const markedShiftCount = [...markedShiftRows].filter((index) => index < cues.length).length;
  const shiftLineCount = shiftScope === "marked" ? markedShiftCount
    : shiftScope === "all" ? cues.length
    : shiftScope === "following" ? cues.length - selectedIndex : Number(cues.length > 0);
  const showStatus = Boolean(status && /^(?:Hata:|Uyarı:|Geçersiz |Kaydırma uygulanmadı|Kaydırma için|Eşleşen metin bulunamadı|Uygulanacak .* yok|Eklenecek metin .* boş|Özel zaman aralığı geçersiz|Her iki ikinci nokta)/.test(status));
  const shiftMs = Number(shiftOffset);
  const canShift = shiftOffset.trim() !== "" && Number.isSafeInteger(shiftMs) && shiftMs !== 0 && shiftLineCount > 0;

  const editAuxPanel = filePicker && doc && !dualMode && studioTab === "Düzenleme" && (
    <div className={wideEditLayout ? "studio-aux-card" : "studio-aux-card studio-aux-inline"} hidden={!auxTab} aria-label="Yardımcı altyazı araçları">
                <div className="studio-aux-body">
                  <details className={`studio-aux-pane${auxTab === "bul" ? " is-active" : ""}`} open={auxTab === "bul"}>
                    <summary onClick={() => setAuxTab("bul")}>Bul ve değiştir</summary>
                    <form className="studio-find-replace-grid" onSubmit={handleReplace}>
                      <div className="studio-fr-row">
                        <label className="studio-fr-label" htmlFor="studio-fr-search">Aranan metin</label>
                        <div className="studio-fr-input-wrap">
                          <input
                            id="studio-fr-search"
                            name="search"
                            required
                            disabled={busy}
                            value={findQuery}
                            onChange={(e) => setFindQuery(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                jumpFindMatch(e.shiftKey ? -1 : 1);
                              }
                            }}
                          />
                          {findQuery && (
                            <span className="studio-fr-count" aria-live="polite">
                              {findMatches.length > 0
                                ? `${activeFindPosition >= 0 ? activeFindPosition + 1 : 1}/${findMatches.length}`
                                : "0"}
                            </span>
                          )}
                        </div>
                        <div className="studio-fr-nav">
                          <button
                            type="button"
                            disabled={busy || findMatches.length === 0}
                            title="Önceki eşleşmeye git (Shift+Enter)"
                            onClick={() => jumpFindMatch(-1)}
                          >
                            ← Önceki
                          </button>
                          <button
                            type="button"
                            disabled={busy || findMatches.length === 0}
                            title="Sonraki eşleşmeye git (Enter)"
                            onClick={() => jumpFindMatch(1)}
                          >
                            Sonraki →
                          </button>
                        </div>
                      </div>
                      <div className="studio-fr-row">
                        <label className="studio-fr-label" htmlFor="studio-fr-replace">Yeni metin</label>
                        <div className="studio-fr-input-wrap">
                          <input id="studio-fr-replace" name="replacement" disabled={busy} />
                        </div>
                        <button type="submit" className="studio-fr-submit" disabled={busy}>Tümünü değiştir</button>
                      </div>
                      <div className="studio-fr-checks">
                        <label className="studio-fr-check">
                          <input
                            type="checkbox"
                            name="caseSensitive"
                            disabled={busy}
                            checked={findCaseSensitive}
                            onChange={(e) => setFindCaseSensitive(e.target.checked)}
                          />{" "}
                          Büyük/küçük harf
                        </label>
                        <label className="studio-fr-check">
                          <input
                            type="checkbox"
                            name="wholeWord"
                            disabled={busy}
                            checked={findWholeWord}
                            onChange={(e) => setFindWholeWord(e.target.checked)}
                          />{" "}
                          Tam sözcük
                        </label>
                      </div>
                    </form>
                  </details>
                  {selectionId !== undefined && (
                    <details className={`studio-aux-pane${auxTab === "kodlama" ? " is-active" : ""}`} open={auxTab === "kodlama"}>
                      <summary onClick={() => setAuxTab("kodlama")}>Kodlama</summary>
                      <p className="studio-aux-meta">Kaynak kodlama · {doc.encoding}</p>
                      <div className="action-row">
                        <label>Hedef kodlama
                          <select value={outputEncoding} disabled={busy}
                            onChange={(event) => setOutputEncoding(event.target.value as SubtitleOutputEncoding | "")}>
                            <option value="">Kaynak kodlamayı koru</option>
                            <option value="utf-8">UTF-8</option>
                            <option value="utf-8-sig">UTF-8 BOM</option>
                            <option value="utf-16le">UTF-16 LE</option>
                            <option value="utf-16be">UTF-16 BE</option>
                            <option value="cp1254">Windows-1254 (Türkçe)</option>
                          </select>
                        </label>
                        <button type="button" onClick={() => void saveEncodedCopy()} disabled={busy}>SRT kopyası kaydet</button>
                      </div>
                    </details>
                  )}
                  <SubtitleRecapTools
                    key={selectionId ?? doc.relative} filename={doc.relative} cues={cues} selected={selectedIndex}
                    disabled={busy} forceOpen={auxTab === "onceki"} onActivate={() => setAuxTab("onceki")}
                    onChange={(next, index) => {
                      pushCues(next);
                      setSelectedIndex(index);
                      setReveal({ index });
                    }} />
                  <details className={`studio-aux-pane${auxTab === "imza" ? " is-active" : ""}`} open={auxTab === "imza"}>
                    <summary onClick={() => setAuxTab("imza")}>Toplu SRT Metin / İmza Ekle</summary>
                    <div className="action-row">
                      <label style={{ flex: "1 1 220px" }}>
                        Eklenecek metin / çevirmen imzası
                        <textarea
                          rows={2}
                          value={batchInsertText}
                          disabled={busy}
                          placeholder="Örn: Çeviri: MediAsist"
                          onChange={(e) => setBatchInsertText(e.target.value)}
                        />
                      </label>
                      <label>
                        Konum
                        <select
                          value={batchInsertPos}
                          disabled={busy}
                          onChange={(e) => setBatchInsertPos(e.target.value as "start" | "end" | "custom")}
                        >
                          <option value="start">Başa ekle (00:00:00 → 00:00:03)</option>
                          <option value="end">Sona ekle (son satırdan sonra)</option>
                          <option value="custom">Özel zaman aralığı</option>
                        </select>
                      </label>
                      {batchInsertPos === "custom" && (
                        <>
                          <label>
                            Başlangıç
                            <input value={batchInsertStart} disabled={busy} onChange={(e) => setBatchInsertStart(e.target.value)} />
                          </label>
                          <label>
                            Bitiş
                            <input value={batchInsertEnd} disabled={busy} onChange={(e) => setBatchInsertEnd(e.target.value)} />
                          </label>
                        </>
                      )}
                      <label>
                        <input
                          type="checkbox"
                          checked={batchInsertInPlace}
                          disabled={busy}
                          onChange={(e) => setBatchInsertInPlace(e.target.checked)}
                        />{" "}
                        Orijinal dosyaların üzerine yaz (.bak yedekli)
                      </label>
                      <button
                        type="button"
                        className="release-primary"
                        disabled={busy || !batchInsertText.trim()}
                        onClick={() => void handleBatchInsertText()}
                      >
                        <FolderOpen size={13} aria-hidden="true" /> Klasör seç ve tüm SRT’lere ekle
                      </button>
                    </div>
                  </details>
                  <details className={`studio-aux-pane${auxTab === "ceviri" ? " is-active" : ""}`} open={auxTab === "ceviri"}>
                    <summary onClick={() => setAuxTab("ceviri")}>Çeviri</summary>
                    <div style={{ display: "grid", gap: 6, marginTop: 6 }}>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                        <span style={{ fontSize: "calc(11.5px * var(--font-scale))", color: "var(--text-muted)" }}>
                          Çevirici:{" "}
                          <strong style={{ color: "var(--text-heading)" }}>
                            {translationStatus.active && translationStatus.provider
                              ? translationStatus.provider === "gemini"
                                ? "Google Gemini"
                                : translationStatus.provider === "deepl"
                                  ? "DeepL"
                                  : "Microsoft Translator"
                              : "Bağlı değil"}
                          </strong>
                        </span>
                        <button
                          type="button"
                          disabled={busy || translateBusy}
                          onClick={() => setTranslationModalOpen(true)}
                        >
                          {translationStatus.active ? "Çevirici değiştir" : "Çevirici seç / bağla"}
                        </button>
                        <select
                          aria-label="Hedef çeviri dili"
                          value={translateTargetLang}
                          disabled={busy || translateBusy}
                          onChange={(e) => setTranslateTargetLang(e.target.value)}
                        >
                          <option value="tr">Türkçe</option>
                          <option value="en">İngilizce</option>
                          <option value="de">Almanca</option>
                          <option value="fr">Fransızca</option>
                          <option value="es">İspanyolca</option>
                          <option value="it">İtalyanca</option>
                        </select>
                        <button
                          type="button"
                          className="release-primary"
                          disabled={busy || translateBusy || !cues[selectedIndex]}
                          onClick={() => void handlePreviewTranslateSelectedCue()}
                        >
                          {translateBusy ? "Çevriliyor…" : "Çevir"}
                        </button>
                      </div>
                      <div style={{ display: "grid", gap: 3 }}>
                        <span style={{ fontSize: "calc(11px * var(--font-scale))", fontWeight: 600, color: "var(--text-muted)" }}>
                          Orijinal metin (#{selectedIndex + 1})
                        </span>
                        <div
                          style={{
                            padding: "6px 8px",
                            borderRadius: 6,
                            border: "1px solid var(--border-subtle)",
                            background: "var(--bg-card-alt)",
                            fontFamily: "inherit",
                            fontSize: "calc(12px * var(--font-scale))",
                            lineHeight: 1.4,
                            whiteSpace: "pre-wrap",
                          }}
                        >
                          {cues[selectedIndex]?.text || "—"}
                        </div>
                      </div>
                      <div style={{ display: "grid", gap: 3 }}>
                        <span style={{ fontSize: "calc(11px * var(--font-scale))", fontWeight: 600, color: "var(--accent-teal, #0f766e)" }}>
                          Çeviri ({translateTargetLang === "tr" ? "Türkçe" : translateTargetLang === "en" ? "İngilizce" : translateTargetLang === "de" ? "Almanca" : translateTargetLang === "fr" ? "Fransızca" : translateTargetLang === "es" ? "İspanyolca" : "İtalyanca"})
                        </span>
                        <textarea
                          aria-label="Çeviri sonucu"
                          placeholder="Çeviri burada görünecek; diğer satırlara geçip çevirmeye devam edebilir, sonunda tek seferde uygulayabilirsiniz."
                          rows={2}
                          disabled={busy || translateBusy}
                          value={translatedDrafts[selectedIndex] ?? ""}
                          onChange={(e) => {
                            const val = e.target.value;
                            setTranslatedDrafts((cur) => {
                              if (!val) {
                                const copy = { ...cur };
                                delete copy[selectedIndex];
                                return copy;
                              }
                              return { ...cur, [selectedIndex]: val };
                            });
                          }}
                          style={{
                            width: "100%",
                            boxSizing: "border-box",
                            resize: "vertical",
                            fontFamily: "inherit",
                            fontSize: "calc(12px * var(--font-scale))",
                            lineHeight: 1.4,
                            padding: "6px 8px",
                            borderRadius: 6,
                            border: (translatedDrafts[selectedIndex] ?? "").trim()
                              ? "1.5px solid var(--accent-teal, #0f766e)"
                              : "1px solid var(--border-subtle)",
                          }}
                        />
                      </div>
                      {(() => {
                        const pendingCount = Object.entries(translatedDrafts).filter(
                          ([k, v]) => Boolean(cues[Number(k)]) && v.trim().length > 0,
                        ).length;
                        return (
                          <div className="action-row">
                            <button
                              type="button"
                              className="release-primary"
                              disabled={busy || translateBusy || pendingCount === 0}
                              onClick={handleApplyTranslatedCue}
                            >
                              {pendingCount > 0 ? `Uygula (${pendingCount})` : "Satıra uygula"}
                            </button>
                            <button
                              type="button"
                              disabled={busy || translateBusy || undoStack.length === 0}
                              onClick={handleUndo}
                            >
                              Geri al
                            </button>
                            <button
                              type="button"
                              disabled={busy || translateBusy}
                              onClick={() => { setTranslatedDrafts({}); setAuxTab(""); }}
                            >
                              Kapat
                            </button>
                          </div>
                        );
                      })()}
                    </div>
                  </details>
                  <details className={`studio-aux-pane${auxTab === "word" ? " is-active" : ""}`} open={auxTab === "word"}>
                    <summary onClick={() => setAuxTab("word")}>İsteğe bağlı Microsoft Word yazım denetimi</summary>
                    <div className="action-row">
                      <button type="button" disabled={busy} onClick={() => void handleWordDiagnose()}>
                        Word bağlantısını sına
                      </button>
                      <button type="button" disabled={busy} onClick={() => void handleWordInspect()}>
                        Word ile yazım denetle
                      </button>
                      {wordDiagnosis && <span>{wordDiagnosis.status} — {wordDiagnosis.detail}</span>}
                    </div>
                  </details>
                </div>
              </div>
  );

  const editTools = doc && (
    <div className="studio-edit-tools">
          <SubtitleToolbar
            filePicker={filePicker}
            busy={busy}
            undoCount={undoStack.length}
            redoCount={redoStack.length}
            translationActive={translationStatus.active}
            canDualSave={Boolean(filePicker && dualMode && doc.format === "SRT" && secondDoc?.format === "SRT")}
            onUndo={handleUndo}
            onRedo={handleRedo}
            onWrap={() => void reviewSubtitleTool("wrap")}
            onOverlapSuggest={() => void reviewSubtitleTool("overlap")}
            onReadingDuration={() => void reviewSubtitleTool("duration")}
            onSplitCue={() => reviewSubtitleBlock(false)}
            onJoinCues={() => reviewSubtitleBlock(true)}
            onReferenceTiming={() => void reviewSubtitleTool("reference")}
            onTranslateSelectedCue={() => void handleTranslateSelectedCue()}
            onCompare={handleCompare}
            onUnifiedAudit={() => void handleUnifiedAudit()}
            auditCount={auditOpen ? unifiedAuditItems.length : undefined}
            onOpenTranslationModal={() => void handleOpenTranslationModal()}
            onTurkishReview={handleTurkishReview}
            onSeasonAudit={handleSeasonAudit}
            onSaveVersioned={handleSaveVersioned}
            onExport={handleExport}
            onSaveDraft={() => void handleSaveDraft()}
            onOpenSecondColumn={handleOpenSecondColumn}
            onDualSave={handleDualSave}
            onMenuOpenChange={setToolbarMenuOpen}
          />
          {filePicker && !dualMode && <div className="studio-edit-quick">
            <button
              type="button"
              aria-expanded={auxTab === "bul"}
              onClick={() => {
                const next = auxTab === "bul" ? "" : "bul";
                setAuxTab(next);
                if (next === "bul") {
                  window.setTimeout(() => {
                    const card = document.querySelector<HTMLElement>(".studio-aux-card");
                    if (typeof card?.scrollIntoView === "function") {
                      card.scrollIntoView({ block: "nearest", behavior: "smooth" });
                    }
                    const col = card?.closest<HTMLElement>(".studio-video-column");
                    if (col) col.scrollTop = col.scrollHeight;
                    const input = card?.querySelector<HTMLInputElement>("input[name='search']");
                    input?.focus();
                    input?.select();
                  }, 30);
                }
              }}
            >
              Bul ve değiştir
            </button>
            {!wideEditLayout && <select aria-label="Altyazı araçları" value={auxTab === "bul" ? "" : auxTab}
              onChange={(event) => setAuxTab(event.target.value as typeof auxTab)}>
              <option value="" hidden>Araçlar</option>
              {selectionId !== undefined && <option value="kodlama">Kodlama</option>}
              <option value="onceki">Önceki Bölüm</option>
              <option value="imza">Toplu İmza</option>
              <option value="word">Word</option>
            </select>}
            <button type="button" aria-expanded={!videoCollapsed} onClick={() => setVideoCollapsed(!videoCollapsed)}>
              {videoCollapsed ? "Videoyu göster" : "Videoyu gizle"}
            </button>
          </div>}
          </div>
  );

  const waveformPanel = (
              <section className="sync-card sync-wave-compact" aria-label="Ses dalga formu">
                <div className="sync-subblock-head">
                  <strong>Ses dalga formu</strong>
                  <span>Konuşma dalgasına tıklayıp seçili satırın başlangıç veya bitişini milisaniye hassasiyetle oturtun.</span>
                </div>
                <div className="action-row">
                  {previewVideo?.token ? (
                    <button type="button" disabled={busy} onClick={() => void handleSelectedWaveform(true)}>Videodan dalga formu çıkar</button>
                  ) : (
                    <button type="button" disabled={busy} onClick={() => void handleSelectedWaveform()}>Ses veya video seç</button>
                  )}
                  <details className="sync-wave-options">
                    <summary>Dalga formu ayarları</summary>
                    {previewVideo?.token && <button type="button" disabled={busy} onClick={() => void handleSelectedWaveform()}>Başka ses veya video seç</button>}
                    <button type="button" disabled={busy} onClick={handleWaveformTools}>FFmpeg klasörünü seç</button>
                    <label className="sync-inline-field">Dalga ayrıntısı <select aria-label="Dalga ayrıntısı" value={waveformBins} disabled={busy} onChange={(e) => setWaveformBins(Number(e.target.value))}><option value={800}>Hızlı (800)</option><option value={4000}>Ayrıntılı (4.000)</option><option value={16000}>Yüksek (16.000)</option></select></label>
                  </details>
                </div>
                {waveform && <>
                  {previewVideo && <label className="sync-link-label"><input type="checkbox" checked={waveformLinked} onChange={(e) => {
                    setWaveformPosition(Math.min(videoPosition, waveform.durationMs));
                    setWaveformLinked(e.target.checked);
                  }} /> Dalga formunu videoya bağla (aynı medyayı seçtiyseniz)</label>}
                  <SubtitleWaveform waveform={waveform} position={waveformLinked && previewVideo ? Math.min(videoPosition, waveform.durationMs) : waveformPosition} cue={activeCue} onPosition={(ms) => {
                    setWaveformPosition(ms);
                    if (waveformLinked) requestVideoSeek(ms);
                  }} />
                </>}
                {waveform && activeCue && (
                  <div className="action-row">
                    <button type="button" className="release-primary" disabled={busy} onClick={() => void handlePlaceBoundary("start")}>
                      Satır başlangıcını işaretle
                    </button>
                    <button type="button" disabled={busy} onClick={() => void handlePlaceBoundary("end")}>
                      Satır bitişini işaretle
                    </button>
                  </div>
                )}
              </section>
  );

  const pairingTab = filePicker && studioTab === "Eşleştirme";

  return (
    <section
      className={filePicker ? "studio-panel release-studio" : "dev-panel studio-panel"}
      aria-label="Altyazı düzenleme"
      data-studio-tab={studioTab}
      data-sync-mode={syncMode}
      data-pair-details={pairDetails}
      data-video-collapsed={videoCollapsed}
      onWheel={(e) => {
        if (!filePicker || e.ctrlKey || e.deltaY === 0) return;
        const scroller = workScrollRef.current;
        if (!scroller || scroller.scrollHeight <= scroller.clientHeight + 1) return;
        const target = e.target as HTMLElement | null;
        if (!target) return;
        // Üst şerit, alt çubuk veya kaydırılabilir olmayan alanlarda tekerleği ana çalışma alanına yönlendir.
        const insideWorkScroll = scroller.contains(target);
        if (!insideWorkScroll || target.closest(".studio-video-card")) {
          scroller.scrollTop += e.deltaY;
        }
      }}
      onKeyDown={(e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
          e.preventDefault();
          handleUndo();
        } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
          e.preventDefault();
          handleRedo();
        }
      }}
    >
      {!filePicker && <div className="panel-header">
        <h2>Altyazı Stüdyosu · Düzenleme, Sanal Tablo ve Karşılaştırma</h2>
        <div className="action-row">
          <button type="button" disabled={busy} onClick={handleLoad10kSynthetic}>
            10.000 satır yükle (sanal tablo)
          </button>
          <button type="button" disabled={busy} onClick={() => setDualMode((v) => !v)}>
            {dualMode ? "Tek Sütun Görünümü" : "Çift Sütun (Dual Studio)"}
          </button>
        </div>
      </div>}

      <div className={filePicker ? "studio-header-bar" : "action-row"}>
        {filePicker && (
          <div className="studio-tab-row">
            <nav className="archive-seg-tabs workspace-header-tabs" aria-label="Altyazı çalışma alanı">
              {(["Düzenleme", "Senkron", "Eşleştirme", "Altyazı Bul", "Çeviri"] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  aria-pressed={studioTab === tab}
                  aria-label={tab}
                  title={tab}
                  className={studioTab === tab ? "is-active" : undefined}
                  disabled={busy}
                  onClick={() => { setToolbarMenuOpen(false); setTimingToolsOpen(false); setStudioTab(tab); }}
                >
                  {tab === "Düzenleme" ? <PenLine size={13} aria-hidden="true" /> : tab === "Eşleştirme" ? <Link2 size={13} aria-hidden="true" /> : tab === "Altyazı Bul" ? <Search size={13} aria-hidden="true" /> : tab === "Çeviri" ? <Languages size={13} aria-hidden="true" /> : <Clock size={13} aria-hidden="true" />} <span>{tab}</span>
                </button>
              ))}
            </nav>
            {pairingTab && (
              <div className="studio-header-tabs">
                <div className="archive-seg-tabs studio-choice-tabs studio-pair-direction-tabs" role="group" aria-label="Eşleştirme yönü">
                  <button
                    type="button"
                    aria-pressed={!pairRenameVideo}
                    className={!pairRenameVideo ? "is-active" : undefined}
                    disabled={busy}
                    onClick={() => {
                      setPairRenameVideo(false);
                      if (pairingPreview) void handlePreviewPairing(false, undefined, false);
                    }}
                  >
                    Altyazı → Video adı
                  </button>
                  <button
                    type="button"
                    aria-pressed={pairRenameVideo}
                    className={pairRenameVideo ? "is-active" : undefined}
                    disabled={busy}
                    onClick={() => {
                      setPairRenameVideo(true);
                      if (pairingPreview) void handlePreviewPairing(false, undefined, true);
                    }}
                  >
                    Video → Altyazı adı
                  </button>
                </div>
              </div>
            )}
            {studioTab === "Senkron" && (
              <div className="studio-header-tabs">
                <nav className="archive-seg-tabs studio-choice-tabs studio-sync-modes" aria-label="Senkron modu">
                  {([
                    ["manual", "Elle", "Altyazı zamanlarını kendiniz ayarlayın."],
                    ["auto", "Otomatik", "Videoyu analiz edip zaman düzeltmesi önerir."],
                    ["batch", "Toplu", "Bir klasördeki eşleşen dosyaları birlikte analiz eder."],
                  ] as const).map(([mode, label, hint]) => (
                    <button key={mode} type="button" aria-pressed={syncMode === mode} disabled={busy}
                      aria-description={hint} data-sync-tip={hint}
                      className={syncMode === mode ? "is-active" : undefined} onClick={() => { setTimingToolsOpen(false); setSyncMode(mode); }}>{label}</button>
                  ))}
                </nav>
              </div>
            )}
          </div>
        )}
        <div className="studio-header-actions">
          <div className="studio-header-left">
            {!filePicker && <>
            <label htmlFor="dev-subtitle-file">Altyazı dosyası</label>{" "}
            <input
              id="dev-subtitle-file"
              value={relative}
              disabled={busy}
              onChange={(e) => setRelative(e.target.value)}
            />{" "}
            </>}
            {pairingTab ? (
              <button className="release-primary studio-pair-source-button" type="button" disabled={busy}
                onClick={() => void handleAddPairingSources()}>
                <FilePlus2 size={14} aria-hidden="true" /> Kaynak ekle
              </button>
            ) : (
              <button className="release-primary studio-open-subtitle" type="button" disabled={busy}
                aria-label={filePicker ? "Altyazı dosyası seç" : undefined}
                title={filePicker ? "Altyazı dosyası seç" : undefined} onClick={() => void handleOpen()}>
                <FilePlus2 size={14} aria-hidden="true" /> <span>{filePicker ? "Altyazı seç" : "Altyazıyı aç"}</span>
              </button>
            )}
            {!pairingTab && filePicker && (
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
                <summary>Sezonluk işlem ▾</summary>
                <div className="mkv-tools-popover archive-tools-popover studio-season-batch-popover" onClick={event => {
                  if (event.target instanceof Element && event.target.closest("button")) {
                    event.currentTarget.closest("details")?.removeAttribute("open");
                  }
                }}>
                  <button type="button" disabled={busy} onClick={() => void handleSeasonBatch("utf8")}>
                    Tüm klasörü UTF-8’e çevir
                  </button>
                  <button type="button" disabled={busy} onClick={() => void handleSeasonBatch("tdk")}>
                    Tüm klasörde TDK/yazım düzelt
                  </button>
                  <button type="button" disabled={busy} onClick={() => void handleSeasonBatch("shift")}>
                    Tüm klasörü kaydır ({shiftOffset || `${shiftStep > 0 ? "+" : ""}${shiftStep}`} ms)
                  </button>
                  <button type="button" disabled={busy} onClick={() => void handleSeasonBatch("fps")}>
                    Tüm klasörde FPS dönüştür ({(Number(fps.trim().replace(",", ".")) || 23.976) === 25 ? "25 → 23.976" : "23.976 → 25"})
                  </button>
                </div>
              </details>
            )}
            {pairingTab ? (
              pairingPreview && pairingPreview.videos.length > 0 ? (
                <select
                  className="studio-file-select"
                  aria-label="Eşleştirme videoları"
                  title={pairSelectedVideo || pairingPreview.videos[0]}
                  value={pairSelectedVideo || pairingPreview.videos[0]}
                  disabled={busy}
                  onChange={(e) => {
                    const nextVideo = e.target.value;
                    setPairSelectedVideo(nextVideo);
                    if (pairDetails && nextVideo) {
                      void previewPairingVideo(nextVideo).then(setPairPreviewVideo).catch((err) => setStatus(`Hata: ${extractError(err)}`));
                    }
                  }}
                >
                  {pairingPreview.videos.map((v, idx) => (
                    <option key={v} value={v}>
                      {idx + 1}/{pairingPreview.videos.length} · {v}
                    </option>
                  ))}
                </select>
              ) : null
            ) : filePicker && doc && availableFiles.length > 1 ? (
              <select
                className="studio-file-select"
                aria-label="Açık altyazı dosyaları"
                title={availableFiles[activeFileIndex] ?? doc.relative}
                value={activeFileIndex}
                disabled={busy}
                onChange={(e) => void handleSwitchBatchFile(Number(e.target.value))}
              >
                {availableFiles.map((fileLabel, idx) => (
                  <option key={`${idx}-${fileLabel}`} value={idx}>
                    {idx + 1}/{availableFiles.length} · {fileLabel}
                  </option>
                ))}
              </select>
            ) : (
              filePicker && doc && <strong className="studio-file-name" title={doc.relative}>{doc.relative}</strong>
            )}
            {!pairingTab && (
              <>
                {filePicker && doc && (
                  <button type="button" className="studio-header-icon studio-danger-btn" disabled={busy}
                    aria-label="Altyazıyı kapat" title="Altyazıyı kapat" onClick={handleCloseSubtitle}>
                    <X size={15} aria-hidden="true" /> <span className="studio-header-icon-label">Kapat</span>
                  </button>
                )}
                {filePicker && selectionId !== undefined && (
                  <button
                    type="button"
                    className="studio-header-icon"
                    aria-label="Klasörü aç"
                    title="Altyazı klasörünü aç"
                    disabled={busy}
                    onClick={() =>
                      void openSelectedSubtitleFolder(selectionId).catch((error) =>
                        setStatus(`Hata: ${extractError(error)}`),
                      )
                    }
                  >
                    <FolderOpen size={15} aria-hidden="true" /> <span className="studio-header-icon-label">Klasörü aç</span>
                  </button>
                )}
                {filePicker && <button type="button" className="studio-header-icon" aria-label="Taslak yükle"
                  title="Taslak yükle" disabled={busy} onClick={() => void handleLoadDraft()}>
                  <History size={15} aria-hidden="true" /> <span className="studio-header-icon-label">Taslak yükle</span>
                </button>}
                <label htmlFor="dev-subtitle-fps" className="studio-fps-inline">
                  FPS
                  <input
                    id="dev-subtitle-fps"
                    title="Kare tabanlı SUB altyazısı ve video kare adımı için FPS"
                    className="compact-input"
                    value={fps}
                    placeholder="23.976"
                    disabled={busy}
                    onChange={(e) => setFps(e.target.value)}
                  />
                </label>
                {studioTab === "Senkron" && syncMode === "manual" && doc && (
                  <button
                    type="button"
                    className="studio-advanced-sync-btn"
                    aria-haspopup="dialog"
                    disabled={busy}
                    onClick={() => setTimingToolsOpen(true)}
                  >
                    <Clock size={14} aria-hidden="true" /> Gelişmiş senkron
                  </button>
                )}
              </>
            )}
          </div>
          {filePicker && doc && studioTab === "Düzenleme" && editTools}
        </div>
      </div>

      <div ref={workScrollRef} className="studio-work-scroll">
      {filePicker && active && studioTab !== "Eşleştirme" && studioTab !== "Altyazı Bul" && studioTab !== "Çeviri" && (
        <NativeDrop hint={studioTab === "Senkron" ? "Zamanlamak için SRT/SUB, video (MKV/MP4), klasör, ZIP veya RAR bırakın." : "Düzenlemek için SRT/SUB, video (MKV/MP4), klasör, ZIP veya RAR bırakın."}
          action="Bırakılan altyazıyı aç" disabled={busy} hidden={Boolean(doc)}
          onChoose={(drop) => void handleOpen(drop.id)} />
      )}

      {filePicker && !doc && studioTab !== "Eşleştirme" && studioTab !== "Altyazı Bul" && studioTab !== "Çeviri" && (
        <div className="wire-studio-empty-grid">
          <div className="release-data-panel">
            <table>
              <thead>
                <tr><th>#</th><th>Başlangıç</th><th>Bitiş</th><th>Altyazı Metni</th></tr>
              </thead>
              <tbody>
                <tr>
                  <td colSpan={4} className="operation-hint">Altyazı satırı yok.</td>
                </tr>
              </tbody>
            </table>
            <div className="wire-confirm-footer">
              <span className="wire-confirm-summary">Değişiklikler kaydedilene kadar kaynak dosya korunur.</span>
            </div>
          </div>
          {previewVideo ? (
            <SubtitleVideoPlayer
              video={previewVideo} cues={cues} selectedIndex={selectedIndex}
              previewSize={previewSize} previewContrast={previewContrast} busy={busy} active={active}
              syncMode={studioTab === "Senkron"} showFineSeek
              onPickVideo={() => void handlePickPreviewVideo()} onCloseVideo={handleClosePreviewVideo}
                onAudioTrackChange={setPreviewAudioOrdinal}
                onAudioTrackError={(error) => setStatus(`Hata: ${error}`)}
              onSelectCueIndex={setSelectedIndex}
              onFallbackTranscode={(token) => void handleFallbackTranscodePreview(token)}
              onSeekWindow={(token, startMs) => void handleSeekPreviewWindow(token, startMs)}
            />
          ) : (
          <aside className="release-data-panel naming-live-preview" aria-label="Altyazı yardımcı paneli">
            <strong>Video · Yazım · Fark · Çeviri</strong>
            <p className="operation-hint">Önizleme ve düzenleme araçları altyazı açılınca etkinleşir.</p>
          </aside>
          )}
        </div>
      )}

      {filePicker && studioTab === "Eşleştirme" && (
        <section className="release-data-panel studio-subpanel studio-pair-tools" data-has-pairing-preview={Boolean(pairingPreview)} aria-label="Video ve altyazı eşleştirme araçları">
          <div className="subtitle-quality-head">
            <div className="subtitle-quality-title">
              <h3>Video ↔ Altyazı Eşleştirme</h3>
            </div>
            <div className="action-row">
              <button type="button" disabled={busy} onClick={handleSeasonAudit}
                title="Sezondaki Türkçe altyazı kapsamını ve kalite bulgularını raporlar.">
                Sezon altyazılarını denetle
              </button>
            </div>
          </div>
          {active && <NativeDrop hint="Bölüm numarasına göre eşleştirmek için video, altyazı, klasör, ZIP veya RAR bırakın."
            disabled={busy} hidden={Boolean(pairingPreview)} onChoose={(drop) => void handleAddPairingSources(drop.id)} />}
        </section>
      )}

      {filePicker && (
        <div style={{ display: studioTab === "Çeviri" ? "contents" : "none" }}>
          <SubtitleTranslatorMode
            active={active && studioTab === "Çeviri"}
            overlaySuppressed={translationModalOpen}
            translationStatus={translationStatus}
            onOpenProviderModal={openTranslationModal}
            onStatus={setStatus}
          />
        </div>
      )}

      {filePicker && studioTab === "Altyazı Bul" && (
        <div
          className="studio-finder-wrap"
          aria-label="Çevrimiçi altyazı arama"
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 8,
            minWidth: 0,
            minHeight: 0,
            flex: "1 1 auto",
            overflow: "hidden",
            boxSizing: "border-box",
          }}
        >
          <div className="studio-header-left studio-finder-toolbar">
            <button
              type="button"
              className="release-primary"
              disabled={busy || osBusy}
              onClick={() => void handleAddPairingSources()}
            >
              <FilePlus2 size={14} aria-hidden="true" /> Kaynak ekle
            </button>
            <input
              type="text"
              aria-label="OpenSubtitles arama"
              placeholder="Dizi / film veya bölüm adı (ör. Chernobyl S01E01)"
              value={osQuery}
              disabled={osBusy}
              style={{ flex: "1 1 200px", minWidth: 0, height: 30, padding: "0 10px", boxSizing: "border-box", borderRadius: 6 }}
              onChange={(e) => setOsQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && osQuery.trim()) {
                  e.preventDefault();
                  void runOpenSubtitlesSearch(osQuery);
                }
              }}
            />
            <select
              aria-label="OpenSubtitles dili"
              value={osLang}
              disabled={osBusy}
              style={{ height: 30, padding: "0 8px" }}
              onChange={(e) => {
                const nextLang = e.target.value;
                setOsLang(nextLang);
                if (osEpisodes.length > 1) {
                  const activeEp = osEpisodes.find((ep) => ep.code === osActiveEpisode) ?? osEpisodes[0];
                  setOsActiveEpisode(activeEp.code);
                  setOsQuery(activeEp.query);
                  void runOpenSubtitlesSearch(
                    activeEp.query,
                    true,
                    osPoster?.tmdbId ? { tmdbId: osPoster.tmdbId, kind: osPoster.kind } : undefined,
                    osEpisodes,
                    nextLang,
                  );
                }
              }}
            >
              <option value="tr">Türkçe</option>
              <option value="en">İngilizce</option>
              <option value="de">Almanca</option>
              <option value="fr">Fransızca</option>
              <option value="es">İspanyolca</option>
            </select>
            <button
              type="button"
              className="release-primary"
              disabled={osBusy || !osQuery.trim()}
              onClick={() => {
                void runOpenSubtitlesSearch(osQuery);
              }}
            >
              Ara
            </button>
            {(osQuery || osPoster || osResults.length > 0 || pairingPreview) && (
              <button
                type="button"
                disabled={osBusy || busy}
                onClick={() => {
                  osScanTokenRef.current += 1;
                  setOsQuery("");
                  setOsPoster(undefined);
                  setOsSelectedId(undefined);
                  setOsEpisodes([]);
                  setOsActiveEpisode("");
                  setOsEpisodeResults({});
                  setOsPreloadProgress(null);
                  setOsResults([]);
                  setOsNotice(undefined);
                  if (pairingPreview) {
                    void handlePreviewPairing(false, {}, undefined, undefined, true);
                  }
                }}
              >
                Temizle
              </button>
            )}
            {(() => {
              const unmatchedVideos = pairingPreview
                ? pairingPreview.rows
                    .filter((r) => !r.sourceName && Boolean(r.videoName))
                    .map((r) => r.videoName as string)
                : [];
              if (unmatchedVideos.length === 0) return null;
              return (
                <button
                  type="button"
                  disabled={osBusy || busy}
                  title="Eşleştirme listesindeki eksik bölümler için en uygun altyazıyı indirip videoların yanına ve eşleştirme listesine ekler."
                  onClick={() => {
                    setOsBusy(true);
                    setOsNotice(`${unmatchedVideos.length} bölüm için altyazı aranıyor ve indiriliyor…`);
                    void downloadOpenSubtitlesForPairing(unmatchedVideos, osLang)
                      .then(async (res) => {
                        const parts: string[] = [];
                        if (res.downloaded > 0) parts.push(`${res.downloaded} indirildi ve eklendi`);
                        if (res.skipped > 0) parts.push(`${res.skipped} zaten mevcut (eklendi)`);
                        if (res.notFound.length > 0) parts.push(`${res.notFound.length} bulunamadı`);
                        if (res.errors.length > 0) parts.push(`Hata: ${res.errors[0]}`);
                        setOsNotice(parts.join(" · ") || "İşlem tamamlandı.");
                        if (res.downloaded > 0 || res.skipped > 0) {
                          await handlePreviewPairing(false);
                        }
                      })
                      .catch((err) => setOsNotice(typeof err === "object" && err && "message" in err ? String(err.message) : "Toplu indirme başarısız."))
                      .finally(() => setOsBusy(false));
                  }}
                >
                  Hepsini bul ve ekle ({unmatchedVideos.length})
                </button>
              );
            })()}
          </div>
          {active && (
            <NativeDrop
              hint="Altyazı aramak için video, klasör, ZIP veya RAR bırakın."
              disabled={busy || osBusy}
              hidden={osResults.length > 0}
              onChoose={(drop) => void handleAddPairingSources(drop.id)}
            />
          )}
          {osPoster && (
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 10,
                padding: "8px 10px",
                borderRadius: 8,
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-card-alt)",
                flexShrink: 0,
                minWidth: 0,
                boxSizing: "border-box",
              }}
            >
              {osPoster.image && (
                <img
                  src={osPoster.image}
                  alt={osPoster.originalTitle || osPoster.title}
                  style={{ width: 60, height: 90, objectFit: "cover", borderRadius: 6, flexShrink: 0 }}
                />
              )}
              <div style={{ flex: "1 1 auto", minWidth: 0, display: "flex", flexDirection: "column", justifyContent: "center", gap: 5, margin: 0, padding: 0 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", margin: 0, padding: 0 }}>
                  <strong style={{ fontSize: "calc(14px * var(--font-scale))", margin: 0, padding: 0 }}>
                    {osPoster.originalTitle && osPoster.originalTitle.toLowerCase() !== osPoster.title.toLowerCase()
                      ? `${osPoster.originalTitle} (${osPoster.title})`
                      : osPoster.title}
                    {osPoster.year ? ` (${osPoster.year})` : ""}
                  </strong>
                  <span style={{ fontSize: "calc(11px * var(--font-scale))", padding: "1px 6px", borderRadius: 999, border: "1px solid var(--border-subtle)", color: "var(--text-muted)" }}>
                    {osPoster.mediaLabel || osPoster.kind}
                  </span>
                </div>
                {(osPoster.network || osPoster.genres || osPoster.tmdbRating) && (
                  <div style={{ fontSize: "calc(11px * var(--font-scale))", color: "var(--text-muted)" }}>
                    {[
                      "TMDB",
                      osPoster.network,
                      osPoster.genres,
                      osPoster.tmdbRating ? `★ ${osPoster.tmdbRating}` : undefined,
                    ].filter(Boolean).join(" · ")}
                  </div>
                )}
                {osPoster.overview && (
                  <p style={{ margin: 0, padding: 0, textIndent: 0, lineHeight: 1.4, fontSize: "calc(11.5px * var(--font-scale))", color: "var(--text-muted)", display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
                    {osPoster.overview}
                  </p>
                )}
              </div>
              {(osPoster.imdbRating || osPoster.imdbId) && (
                <button
                  type="button"
                  disabled={!osPoster.imdbId}
                  title={osPoster.imdbId ? "IMDb sayfasını tarayıcıda aç" : "IMDb puanı"}
                  onClick={() => {
                    if (osPoster.imdbId) void openImdbPage(osPoster.imdbId);
                  }}
                  style={{
                    flexShrink: 0,
                    alignSelf: "flex-start",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 5,
                    height: 28,
                    minHeight: 28,
                    padding: "0 9px",
                    borderRadius: 6,
                    fontWeight: 700,
                    fontSize: "calc(12px * var(--font-scale))",
                    color: "#000000",
                    background: "#f5c518",
                    border: "1px solid #d4a60a",
                    cursor: osPoster.imdbId ? "pointer" : "default",
                  }}
                >
                  <span style={{ fontWeight: 900, letterSpacing: "-0.03em", fontSize: "calc(11px * var(--font-scale))" }}>IMDb</span>
                  {osPoster.imdbRating && <span>★ {osPoster.imdbRating}</span>}
                </button>
              )}
            </div>
          )}
          {osEpisodes.length > 1 && (
            <div
              role="group"
              aria-label="Bölüm seçici"
              style={{
                display: "flex",
                flexWrap: "wrap",
                alignItems: "center",
                gap: 5,
                flexShrink: 0,
                padding: "4px 6px",
                borderRadius: 7,
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-card)",
              }}
            >
              <span style={{ fontSize: "calc(11px * var(--font-scale))", color: "var(--text-muted)", marginRight: 2 }}>
                Bölümler ({osEpisodes.length}){osPreloadProgress ? ` · taranıyor ${osPreloadProgress.done}/${osPreloadProgress.total}` : ""}:
              </span>
              {osEpisodes.map((ep) => {
                const isActive = osActiveEpisode === ep.code;
                const cached = osEpisodeResults[ep.code];
                const cachedCount = cached?.length;
                return (
                  <button
                    key={ep.code}
                    type="button"
                    aria-pressed={isActive}
                    title={cachedCount !== undefined ? `${ep.videoName} · ${cachedCount} sonuç hazır` : `${ep.videoName} için altyazı ara`}
                    onClick={() => {
                      setOsActiveEpisode(ep.code);
                      osActiveEpisodeRef.current = ep.code;
                      setOsQuery(ep.query);
                      if (cached !== undefined) {
                        setOsSelectedId(undefined);
                        setOsResults(cached);
                        setOsNotice(
                          cached.length === 0
                            ? `"${ep.query}" için sonuç bulunamadı.`
                            : `${ep.query} · ${cached.length} sonuç bulundu.`,
                        );
                        return;
                      }
                      void runOpenSubtitlesSearch(
                        ep.query,
                        true,
                        osPoster?.tmdbId ? { tmdbId: osPoster.tmdbId, kind: osPoster.kind } : undefined,
                      );
                    }}
                    style={{
                      height: 24,
                      minHeight: 24,
                      padding: "0 8px",
                      fontSize: "calc(11px * var(--font-scale))",
                      fontWeight: isActive ? 700 : 500,
                      borderRadius: 5,
                      opacity: cachedCount === 0 && !isActive ? 0.6 : 1,
                    }}
                  >
                    {ep.code}{cachedCount !== undefined ? ` (${cachedCount})` : ""}
                  </button>
                );
              })}
            </div>
          )}
          {osResults.length > 0 ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 5, flex: "1 1 auto", minHeight: 0, overflowY: "auto", overflowX: "hidden", minWidth: 0, paddingRight: 6, boxSizing: "border-box" }}>
              {osResults.slice(0, 30).map((hit) => {
                const isSelected = osSelectedId === hit.fileId;
                return (
                <div
                  key={hit.fileId}
                  role="option"
                  aria-selected={isSelected}
                  onClick={() => setOsSelectedId(hit.fileId)}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 8,
                    padding: "6px 10px",
                    border: isSelected ? "1.5px solid var(--accent-teal, #0f766e)" : "1px solid var(--border-subtle)",
                    background: isSelected ? "var(--bg-accent-soft, rgba(15, 118, 110, 0.08))" : undefined,
                    borderRadius: 7,
                    fontSize: "calc(12px * var(--font-scale))",
                    minWidth: 0,
                    cursor: "pointer",
                    boxSizing: "border-box",
                  }}
                >
                  <div style={{ flex: "1 1 auto", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    <strong>{hit.release || hit.fileName}</strong>
                    <span style={{ color: "var(--text-muted)" }}> · {hit.language.toUpperCase()} · {hit.downloadCount} indirme{hit.hearingImpaired ? " · SDH" : ""}</span>
                  </div>
                  <span
                    title="Kaynak site: OpenSubtitles"
                    style={{
                      flexShrink: 0,
                      fontSize: "calc(10.5px * var(--font-scale))",
                      fontWeight: 600,
                      padding: "2px 7px",
                      borderRadius: 999,
                      border: "1px solid var(--border-subtle)",
                      background: "var(--bg-card-alt)",
                      color: "var(--text-muted)",
                      whiteSpace: "nowrap",
                    }}
                  >
                    OpenSubtitles
                  </span>
                  <button
                    type="button"
                    disabled={osBusy}
                    style={{ flexShrink: 0, height: 26, padding: "0 10px" }}
                    onClick={(e) => {
                      e.stopPropagation();
                      setOsSelectedId(hit.fileId);
                      setOsBusy(true);
                      setOsNotice(undefined);
                      const targetVideo = osEpisodes.find((ep) => ep.code === osActiveEpisode)?.videoName
                        ?? pairingPreview?.videos[0];
                      void downloadOpenSubtitlesSubtitle(hit.fileId, hit.fileName, targetVideo)
                        .then((savedPath) => setOsNotice(`Kaydedildi: ${savedPath}`))
                        .catch((err) => setOsNotice(typeof err === "object" && err && "message" in err ? String(err.message) : "İndirme başarısız."))
                        .finally(() => setOsBusy(false));
                    }}
                  >
                    İndir
                  </button>
                </div>
                );
              })}
            </div>
          ) : (
            <p className="operation-hint" style={{ margin: 0 }}>
              OpenSubtitles üzerinden dizi, film veya bölüm adı yazarak altyazı arayabilir; Eşleştirme sekmesindeki eksik bölümler için tek tıkla indirebilirsiniz.
            </p>
          )}
        </div>
      )}

      {filePicker && osNotice && (
        <FeedbackNotice
          as="div"
          role="status"
          tone={osNotice.startsWith("Hata:") || osNotice.includes("başarısız") ? "error" : osBusy ? "progress" : undefined}
          dismissLabel="Altyazı arama bildirimini kapat"
          onDismiss={() => setOsNotice(undefined)}
        >
          {osNotice}
        </FeedbackNotice>
      )}

      {filePicker && studioTab === "Eşleştirme" && pairingNotice && (
        <FeedbackNotice as="div" dismissLabel="Eşleştirme bildirimini kapat" onDismiss={() => setPairingNotice(undefined)}>
          {pairingNotice}
        </FeedbackNotice>
      )}

      {filePicker && studioTab === "Eşleştirme" && pairingPreview && (
        <section className="release-data-panel studio-subpanel studio-pair-plan" aria-label="Video ve altyazı eşleştirme planı">
          <h2>Eşleştirme Önizlemesi · {pairingPreview.folder}</h2>
          <div className="action-row studio-subpanel-pad">
            <label><input type="checkbox" checked={pairKeepLang} disabled={busy} onChange={(e) => {
              setPairKeepLang(e.target.checked);
              void handlePreviewPairing(false, undefined, undefined, { preserveLanguage: e.target.checked, preserveForced: pairKeepForced, preserveSdh: pairKeepSdh });
            }} /> Dil etiketi (.tr/.en)</label>
            <label><input type="checkbox" checked={pairKeepForced} disabled={busy} onChange={(e) => {
              setPairKeepForced(e.target.checked);
              void handlePreviewPairing(false, undefined, undefined, { preserveLanguage: pairKeepLang, preserveForced: e.target.checked, preserveSdh: pairKeepSdh });
            }} /> Forced koru</label>
            <label><input type="checkbox" checked={pairKeepSdh} disabled={busy} onChange={(e) => {
              setPairKeepSdh(e.target.checked);
              void handlePreviewPairing(false, undefined, undefined, { preserveLanguage: pairKeepLang, preserveForced: pairKeepForced, preserveSdh: e.target.checked });
            }} /> SDH/CC koru</label>
          </div>
          <div className="action-row studio-subpanel-pad" aria-label="Eşleştirme durumu">
            {([["all", "Tümü"], ["ready", "Hazır"], ["ambiguous", "Belirsiz"], ["unmatched", "Eşleşmedi"]] as const).map(([filter, label]) => (
              <button key={filter} type="button" aria-pressed={pairFilter === filter}
                onClick={() => setPairFilter(filter)}>{label} ({pairingPreview.rows.filter((row) => filter === "all" || pairRowStatus(row) === filter).length})</button>
            ))}
            <button
              type="button"
              aria-expanded={pairDetails}
              onClick={() => {
                const nextOpen = !pairDetails;
                setPairDetails(nextOpen);
                if (nextOpen && pairingPreview && pairingPreview.videos.length > 0) {
                  const target = pairSelectedVideo && pairingPreview.videos.includes(pairSelectedVideo)
                    ? pairSelectedVideo
                    : pairingPreview.videos[0];
                  setPairSelectedVideo(target);
                  if (!pairPreviewVideo || pairPreviewVideo.fileName !== target) {
                    void previewPairingVideo(target).then(setPairPreviewVideo).catch((err) => setStatus(`Hata: ${extractError(err)}`));
                  }
                }
              }}
            >
              Video ayrıntıları
            </button>
          </div>
          <div className="studio-pair-table"><table>
            <thead>
              <tr><th>Bölüm</th><th>Video</th><th>Altyazı</th><th>Hedef ad</th><th>Durum</th></tr>
            </thead>
            <tbody>
              {(() => {
                const visiblePairRows = pairingPreview.rows.filter((row) => pairFilter === "all" || pairRowStatus(row) === pairFilter);
                const swapPairVideos = (indexA: number, indexB: number) => {
                  const a = visiblePairRows[indexA];
                  const b = visiblePairRows[indexB];
                  if (!a?.sourceName || !b?.sourceName) return;
                  const videoA = pairManualMap[a.sourceName] ?? a.videoName ?? "";
                  const videoB = pairManualMap[b.sourceName] ?? b.videoName ?? "";
                  const next = { ...pairManualMap };
                  if (videoB) next[a.sourceName] = videoB;
                  else delete next[a.sourceName];
                  if (videoA) next[b.sourceName] = videoA;
                  else delete next[b.sourceName];
                  setPairManualMap(next);
                  void handlePreviewPairing(false, next);
                };
                return visiblePairRows.map((row, rowIdx) => (
                <tr key={row.sourceName || `video:${row.videoName}`}>
                  <td>{row.episode ?? "—"}</td>
                  <td title={row.videoName ?? undefined}>
                    {row.sourceName ? (
                      <div className="pair-video-cell">
                        <select
                          disabled={busy}
                          aria-label={`${row.sourceName} için video seç`}
                          value={pairManualMap[row.sourceName] ?? row.videoName ?? ""}
                          onChange={(e) => {
                            const next = { ...pairManualMap };
                            if (e.target.value) next[row.sourceName] = e.target.value;
                            else delete next[row.sourceName];
                            setPairManualMap(next);
                            void handlePreviewPairing(false, next);
                          }}
                        >
                          <option value="">— Otomatik / Seçilmedi —</option>
                          {pairingPreview.videos.map((v) => (
                            <option key={v} value={v}>{v}</option>
                          ))}
                        </select>
                        {visiblePairRows.length > 1 && (
                          <span className="pair-swap-btns">
                            <button
                              type="button"
                              className="pair-swap-btn"
                              aria-label={`${row.sourceName} videosunu yukarıdakiyle değiştir`}
                              title="Yukarıdaki satırla videoyu yer değiştir"
                              disabled={busy || rowIdx === 0 || !visiblePairRows[rowIdx - 1]?.sourceName}
                              onClick={() => swapPairVideos(rowIdx, rowIdx - 1)}
                            >
                              ↑
                            </button>
                            <button
                              type="button"
                              className="pair-swap-btn"
                              aria-label={`${row.sourceName} videosunu aşağıdakiyle değiştir`}
                              title="Aşağıdaki satırla videoyu yer değiştir"
                              disabled={busy || rowIdx === visiblePairRows.length - 1 || !visiblePairRows[rowIdx + 1]?.sourceName}
                              onClick={() => swapPairVideos(rowIdx, rowIdx + 1)}
                            >
                              ↓
                            </button>
                          </span>
                        )}
                      </div>
                    ) : row.videoName}
                  </td>
                  <td title={row.sourceName}>{row.sourceName || "—"}</td>
                  <td title={row.targetName ?? undefined} data-pair-target={
                    !row.blocked && row.targetName && row.targetName.toLowerCase() !==
                      (pairRenameVideo ? row.videoName : row.sourceName)?.toLowerCase() ? "changed" : undefined
                  }>{row.targetName ?? "—"}</td>
                  <td title={row.state}><span data-pair-state={pairRowStatus(row)}>{row.state}</span></td>
                </tr>
                ));
              })()}
            </tbody>
          </table></div>
        </section>
      )}

      {filePicker && studioTab === "Eşleştirme" && pairDetails && (
        <div className="studio-pair-preview">
          <SubtitleVideoPlayer
            video={pairPreviewVideo}
            cues={cues}
            selectedIndex={selectedIndex}
            previewSize={previewSize}
            previewContrast={previewContrast}
            busy={busy}
            active={active}
            onPickVideo={() => void handlePickPreviewVideo(true)}
            onCloseVideo={handleClosePreviewVideo}
                onAudioTrackChange={setPreviewAudioOrdinal}
                onAudioTrackError={(error) => setStatus(`Hata: ${error}`)}
            onSelectCueIndex={setSelectedIndex}
            onFallbackTranscode={(token) => void handleFallbackTranscodePreview(token)}
            onSeekWindow={(token, startMs) => void handleSeekPreviewWindow(token, startMs)}
          />
        </div>
      )}
      {filePicker && studioTab === "Senkron" && syncMode === "manual" && !doc && waveformPanel}
      {filePicker && studioTab === "Senkron" && syncMode === "auto" && (
        <div className="sync-dashboard" aria-busy={busy}>
          <section className="sync-card" aria-label="Otomatik senkron">
            <div className="sync-card-head">
              <h3><AudioWaveform size={15} aria-hidden="true" /> Otomatik Senkron</h3>
              {previewVideo?.fileName && <span className="naming-count-pill">{previewVideo.fileName}</span>}
            </div>
            <div className="sync-card-body">
              <div className="sync-subblock">
                <div className="sync-subblock-head">
                  <span>Videonun ses izinden veya eşleşen bir referans altyazıdan zaman farkını otomatik hesaplayın.</span>
                </div>
                <div className="action-row">
                  {doc && (
                    <button type="button" className="release-primary" disabled={busy} onClick={() => void handleSingleAutoSync(Boolean(previewVideo?.token))}>
                      <Sparkles size={13} aria-hidden="true" /> Videoyla otomatik senkron analiz et
                    </button>
                  )}
                  {doc && previewVideo?.token && <button type="button" disabled={busy} onClick={() => void handleSingleAutoSync()}>Başka videoyla analiz et</button>}
                  {doc && (
                    <button type="button" disabled={busy} onClick={() => void reviewSubtitleTool("reference")}>
                      Referans altyazıyla hizala
                    </button>
                  )}
                  {doc && (
                    <button type="button" disabled={busy} onClick={() => void reviewSubtitleTool("overlap")}>
                      Çakışmaları öner
                    </button>
                  )}
                </div>
                {singleSyncResult && (
                  <FeedbackNotice as="div" dismissLabel="Öneriyi kapat" onDismiss={() => setSingleSyncResult(undefined)}>
                    <strong>{singleSyncResult.videoName} · {singleSyncResult.state}</strong>
                    {singleSyncResult.offsetMs != null && <span>Kayma: {singleSyncResult.offsetMs} ms</span>}
                    {singleSyncResult.scale != null && <span>Zaman ölçeği: {singleSyncResult.scale.toFixed(6)}</span>}
                    {activeCue && singleSyncResult.proposedCues?.[selectedIndex] && <span>Seçili satır: {formatTimestampMs(activeCue.start)} → {formatTimestampMs(singleSyncResult.proposedCues[selectedIndex].start)}</span>}
                    {singleSyncResult.reasons.length > 0 && <span>{singleSyncResult.reasons.join(" ")}</span>}
                    {singleSyncResult.proposedCues && (
                      <div className="action-row">
                        <button type="button" className="release-primary" disabled={busy} onClick={handleApplySingleSyncProposal}>
                          Öneriyi tabloya uygula
                        </button>
                        {previewVideo?.token && singleSyncResult.proposedCues[selectedIndex] && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => {
                              const proposedStart = singleSyncResult.proposedCues?.[selectedIndex]?.start;
                              if (proposedStart != null) {
                                setSyncMode("manual");
                                setVideoSeekRequest((prev) => ({ seq: (prev?.seq ?? 0) + 1, ms: proposedStart }));
                              }
                            }}
                          >
                            Videoda test et
                          </button>
                        )}
                      </div>
                    )}
                  </FeedbackNotice>
                )}
              </div>
              <div className="sync-subblock">
                <div className="sync-subblock-head">
                  <span>Nasıl çalışır?</span>
                </div>
                <p style={{ margin: 0, fontSize: "calc(12px * var(--font-scale))", color: "var(--text-muted)", lineHeight: 1.45 }}>
                  1) Videodaki konuşma etkinliğini FFmpeg ile tarar veya referans SRT ile satırları eşleştirir · 2) Bulunan kaymayı (ms) ve hız ölçeğini uygulamadan önce gösterir · 3) Onayladığınızda tabloya geri alınabilir (Ctrl+Z) olarak işler.
                </p>
              </div>
            </div>
          </section>
        </div>
      )}

      {doc && (
        <div data-testid="subtitle-doc-summary" className="studio-body">
          {(!filePicker || studioTab === "Düzenleme") && <>
          {!filePicker && editTools}

          {filePicker && auditOpen && (
            <SubtitleAuditPanel
              items={unifiedAuditItems}
              cues={activeAuditCues}
              previewOpen={auditPreviewOpen}
              onPreviewOpenChange={setAuditPreviewOpen}
              thresholds={auditThresholds}
              busy={busy}
              dualTargets={
                dualMode && secondDoc
                  ? {
                      primaryLabel: doc.relative,
                      secondaryLabel: secondDoc.relative,
                      active: auditTarget,
                      onChange: (target) => {
                        void handleUnifiedAudit(target);
                      },
                    }
                  : undefined
              }
              onChangeThresholds={setAuditThresholds}
              onJumpToRow={(idx) => {
                if (dualMode && secondDoc && auditTarget === "secondary") {
                  setSecondIndex(idx);
                  setSecondReveal({ index: idx });
                } else {
                  setSelectedIndex(idx);
                  setReveal({ index: idx });
                  if (previewVideo && cues[idx]) {
                    setVideoSeekRequest((prev) => ({ seq: (prev?.seq ?? 0) + 1, ms: cues[idx].start }));
                  }
                }
              }}
              onApplyFixes={handleApplyAuditFixes}
              onClose={() => {
                setAuditPreviewOpen(false);
                setAuditOpen(false);
                setQualityReport(undefined);
                setTurkishProposals([]);
              }}
            />
          )}

          {!filePicker && turkishProposalCues === cues && turkishProposals.length > 0 && (
            <section className="release-data-panel studio-subpanel studio-proposals-compact" aria-label="Sözlük ve yazım önerileri">
              <div className="subtitle-quality-head">
                <div className="subtitle-quality-title">
                  <h3>Sözlük / Yazım İncelemesi</h3>
                  <span className="naming-count-pill">{turkishProposals.length} öneri</span>
                </div>
                <div className="action-row">
                  <button type="button" className="release-primary" disabled={busy} onClick={() => void handleApplyProposalDecisions()}>
                    Onaylı ve otomatik düzeltmeleri uygula
                  </button>
                  <button type="button" disabled={busy} onClick={() => setTurkishProposals([])}>
                    Listeyi kapat
                  </button>
                </div>
              </div>
              <div className="studio-proposals-scroll">
              <table>
                <thead>
                  <tr><th>Satır</th><th>Kategori</th><th>İfade</th><th>Öneri</th><th>Karar</th></tr>
                </thead>
                <tbody>
                  {turkishProposals.slice(0, 50).map((prop, idx) => (
                    <tr key={`${prop.cue}-${prop.index}`}>
                      <td>
                        <button type="button" onClick={() => {
                          setSelectedIndex(prop.cue);
                          setReveal({ index: prop.cue });
                          if (previewVideo && cues[prop.cue]) {
                            setVideoSeekRequest((prev) => ({ seq: (prev?.seq ?? 0) + 1, ms: cues[prop.cue].start }));
                          }
                        }}>
                          #{prop.cue + 1}
                        </button>
                      </td>
                      <td>{prop.category}</td>
                      <td><code>{prop.phrase}</code></td>
                      <td>{prop.choices.filter(Boolean).join(" / ") || "(Temizle)"}</td>
                      <td>
                        <select
                          aria-label={`Öneri ${idx + 1} kararı`}
                          value={prop.decision}
                          disabled={prop.start < 0}
                          onChange={(e) => {
                            const decision = e.target.value;
                            setTurkishProposals((prev) =>
                              prev.map((item, i) =>
                                i === idx
                                  ? {
                                      ...item,
                                      decision,
                                      replacement: decision === "Kabul" ? (item.choices[0] ?? "") : item.replacement,
                                    }
                                  : item,
                              ),
                            );
                          }}
                        >
                          <option value="Otomatik">Otomatik</option>
                          <option value="Kabul">Kabul</option>
                          <option value="Beklet">Beklet</option>
                          <option value="Reddet">Reddet</option>
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            </section>
          )}

          {!filePicker && <>
          <div className="action-row">
            <label htmlFor="dev-compare-file">Kaynak SRT (karşılaştırma)</label>{" "}
            <input
              id="dev-compare-file"
              value={compareRelative}
              disabled={busy}
              onChange={(e) => setCompareRelative(e.target.value)}
            />{" "}
            <button type="button" disabled={busy} onClick={handleCompare}>
              Altyazıları karşılaştır
            </button>{" "}
            <button type="button" disabled={busy} onClick={handleOpenSecondColumn}>
              İkinci sütuna aç
            </button>{" "}
            {dualMode && secondDoc && (
              <button type="button" disabled={busy} onClick={handleDualSave}>
                İki sütunu kaydet
              </button>
            )}
          </div>

          <div className="action-row">
            <label htmlFor="dev-waveform-video">Ses/Video (dalga formu)</label>{" "}
            <input
              id="dev-waveform-video"
              value={videoRelative}
              disabled={busy}
              onChange={(e) => setVideoRelative(e.target.value)}
            />{" "}
            <button type="button" disabled={busy} onClick={handleWaveform}>
              Dalga formu çıkar
            </button>
          </div>
          </>}

          {activeCue && !filePicker && (
            <div
              className="subtitle-live-preview"
              data-preview-size={previewSize}
              data-preview-contrast={previewContrast ? "high" : "normal"}
              data-testid="subtitle-live-preview"
            >
              <span className="subtitle-preview-caption">
                Önizleme · Satır #{selectedIndex + 1} ({cues.length} toplam)
              </span>
              <p className="subtitle-preview-text">{activeCue.text}</p>
            </div>
          )}

          {comparison && (
            <p data-testid="subtitle-compare-summary">
              Ortak inceleme: {comparison.mergedReview.length} kayıt
              {comparison.offsetSuggestion
                ? ` · Kayma önerisi: ${comparison.offsetSuggestion.kaymaMs} ms`
                : ""}
            </p>
          )}
          {turkishSummary && <p>{turkishSummary}</p>}
          {waveformInfo && <p>{waveformInfo}</p>}

          {!filePicker && findings && (
            <section aria-label="Altyazı kalite bulguları" className="subtitle-quality subtitle-quality-compact">
              <div className="subtitle-quality-head">
                <div className="subtitle-quality-title">
                  <h3>Kalite bulguları</h3>
                  <FeedbackNotice role="status">{findings.length === 0 ? "Kalite sorunu bulunamadı." : `${findings.length} kalite bulgusu`}</FeedbackNotice>
                </div>
                <div className="action-row">
                  {findings.length > QUALITY_PAGE_SIZE && (
                    <>
                      <button type="button" disabled={qualityPage === 0} onClick={() => setQualityPage(qualityPage - 1)}>Önceki bulgular</button>
                      <span className="naming-count-pill">{qualityStart + 1}–{Math.min(findings.length, qualityStart + QUALITY_PAGE_SIZE)} / {findings.length}</span>
                      <button type="button" disabled={qualityStart + QUALITY_PAGE_SIZE >= findings.length}
                        onClick={() => setQualityPage(qualityPage + 1)}>Sonraki bulgular</button>
                    </>
                  )}
                  <button type="button" aria-label="Kalite bulgularını kapat" onClick={() => setQualityReport(undefined)}>Kapat</button>
                </div>
              </div>
              {findings.length > 0 && <ol className="subtitle-quality-list" start={qualityStart + 1}>
                {findings.slice(qualityStart, qualityStart + QUALITY_PAGE_SIZE).map((finding, offset) => (
                  <li key={qualityStart + offset}>
                    <div className="subtitle-quality-item-text">
                      <strong>{finding.tur} · {finding.onem}</strong>
                      <span>{formatTimestampMs(finding.baslangicMs)} – {formatTimestampMs(finding.bitisMs)} · {finding.aciklama}</span>
                    </div>
                    <div className="subtitle-quality-item-actions">
                      {finding.hedefSatirlari.map((index) => (
                        <button key={index} type="button" disabled={busy || !cues[index]}
                          onClick={() => {
                            setSelectedIndex(index);
                            setReveal({ index });
                            if (previewVideo && cues[index]) {
                              setVideoSeekRequest((prev) => ({ seq: (prev?.seq ?? 0) + 1, ms: cues[index].start }));
                            }
                          }}>
                          {index + 1}. satıra git
                        </button>
                      ))}
                    </div>
                  </li>
                ))}
              </ol>}
            </section>
          )}

          </>}
          {!wideEditLayout && editAuxPanel}
          <div
            ref={studioColsRef}
            className={
              dualMode && (!filePicker || studioTab === "Düzenleme")
                ? "studio-columns studio-columns-dual"
                : filePicker && studioTab !== "Eşleştirme"
                  ? "studio-columns studio-columns-2x2 studio-columns-resizable"
                  : filePicker
                    ? "studio-columns studio-columns-2x2"
                    : "studio-columns"
            }
            style={
              filePicker && !dualMode && studioTab !== "Eşleştirme" && studioColPct !== null
                ? { gridTemplateColumns: `minmax(260px, ${studioColPct}%) 10px minmax(260px, ${100 - studioColPct}%)` }
                : undefined
            }
          >
            <div
              ref={syncGridColRef}
              tabIndex={0}
              className="studio-grid-table"
              style={syncCuePanelHeight !== null ? ({ "--sync-cue-panel-height": `${syncCuePanelHeight}px`, outline: "none" } as CSSProperties) : { outline: "none" }}
              onKeyDown={(e) => {
                const target = e.target as HTMLElement | null;
                if (target && (target.tagName === "TEXTAREA" || target.tagName === "INPUT" || target.tagName === "SELECT")) {
                  return;
                }
                if (e.key === "ArrowDown" && cues.length > 0) {
                  e.preventDefault();
                  const next = Math.min(cues.length - 1, selectedIndex + 1);
                  selectWorkspaceCue(next, false);
                } else if (e.key === "ArrowUp" && cues.length > 0) {
                  e.preventDefault();
                  const prev = Math.max(0, selectedIndex - 1);
                  selectWorkspaceCue(prev, false);
                }
              }}
            >
              {filePicker && dualMode && studioTab === "Düzenleme" && (
                <div className="studio-dual-col-head">
                  <h3 title={doc.relative}>{doc.relative}</h3>
                  {secondDoc && (
                    <button
                      type="button"
                      className="studio-dual-close"
                      disabled={busy}
                      title="1. altyazıyı kapat ve 2. altyazıyla devam et"
                      onClick={handleClosePrimaryInDual}
                    >
                      × Kapat
                    </button>
                  )}
                </div>
              )}
              <VirtualizedSubtitleTable
                cues={cues}
                showTimingColumns={showTimingColumns}
                onToggleTimingColumns={() => setShowTimingColumns((v) => !v)}
                showCpsColumn={showCpsColumn}
                onToggleCpsColumn={() => setShowCpsColumn((v) => !v)}
                markedCues={markedForReview}
                onToggleMark={filePicker && studioTab === "Düzenleme" ? toggleReviewMark : undefined}
                onJumpToMarked={(index) => {
                  selectWorkspaceCue(index);
                  setReveal({ index });
                }}
                selectedIndex={selectedIndex}
                reveal={reveal}
                followSelection={Boolean(previewVideo) && (!dualMode || studioTab !== "Düzenleme")}
                readOnly={busy}
                multiSelection={filePicker && studioTab === "Senkron" && syncMode === "manual" && !busy && !timingToolsOpen
                  ? { indices: markedShiftRows, onChange: setMarkedShiftRows } : undefined}
                onSelectIndex={(idx) => selectWorkspaceCue(idx, true)}
                onStartEditing={(idx) => selectWorkspaceCue(idx)}
                onUpdateCueText={handleInlineCueEdit}
                label="Birincil altyazı tablosu"
              />
      {filePicker && doc && studioTab === "Senkron" && syncMode === "manual" && (
        <>
          <div
            className="studio-vertical-splitter"
            role="separator"
            aria-orientation="horizontal"
            aria-label="Tablo ve seçili satır yüksekliğini ayarla"
            title="Sürükleyerek yüksekliği ayarlayın (çift tık: sıfırla)"
            onDoubleClick={() => setSyncCuePanelHeight(null)}
            onMouseDown={(e) => {
              e.preventDefault();
              const container = syncGridColRef.current;
              const panel = container?.querySelector<HTMLElement>(".sync-cue-panel");
              if (!container || !panel) return;
              const startY = e.clientY;
              const startH = panel.getBoundingClientRect().height;
              const maxH = Math.max(180, Math.floor(container.getBoundingClientRect().height * 0.72));
              const onMove = (ev: MouseEvent) => {
                const next = Math.max(110, Math.min(maxH, Math.round(startH - (ev.clientY - startY))));
                setSyncCuePanelHeight(next);
              };
              const onUp = () => {
                window.removeEventListener("mousemove", onMove);
                window.removeEventListener("mouseup", onUp);
              };
              window.addEventListener("mousemove", onMove);
              window.addEventListener("mouseup", onUp);
            }}
          />
          <SyncCuePanel key={selectionId ?? doc.sha256} cue={activeCue} cueIndex={selectedIndex}
          cueCount={cues.length} busy={busy} hasVideo={Boolean(previewVideo)} videoPosition={videoPosition}
          undoCount={undoStack.length} redoCount={redoStack.length}
          markedCount={markedShiftCount} onClearMarked={() => setMarkedShiftRows(new Set())}
          onUndo={handleUndo} onRedo={handleRedo}
          onSelect={(idx) => { selectWorkspaceCue(idx); setReveal({ index: idx }); }}
          onSeek={requestVideoSeek} onError={setStatus}
          onTiming={(start, end) => {
            if (!activeCue || busy) return;
            pushCues(cues.map((cue, idx) => idx === selectedIndex ? { ...cue, start, end } : cue));
            setStatus(`${selectedIndex + 1}. satırın zamanlaması güncellendi.`);
          }} />
        </>
      )}
            </div>
            {filePicker && !dualMode && studioTab !== "Eşleştirme" && (
              <div
                className="studio-col-splitter"
                role="separator"
                aria-orientation="vertical"
                aria-label="Altyazı tablosu ve video alanını boyutlandır"
                title="Sürükleyerek genişliği ayarla · Sıfırlamak için çift tıkla"
                onDoubleClick={() => setStudioColPct(null)}
                onPointerDown={(event) => {
                  if (event.button !== 0 || !studioColsRef.current) return;
                  event.preventDefault();
                  const rect = studioColsRef.current.getBoundingClientRect();
                  if (rect.width <= 40) return;
                  const onMove = (ev: PointerEvent) => {
                    const pct = Math.max(30, Math.min(72, Math.round(((ev.clientX - rect.left) / rect.width) * 100)));
                    setStudioColPct(pct);
                  };
                  const onUp = () => {
                    window.removeEventListener("pointermove", onMove);
                    window.removeEventListener("pointerup", onUp);
                  };
                  window.addEventListener("pointermove", onMove);
                  window.addEventListener("pointerup", onUp);
                }}
              />
            )}
            <div className="studio-video-column"
              style={videoStageHeight !== null ? ({ "--studio-resized-preview-height": `${videoStageHeight}px` } as CSSProperties) : undefined}>
            {filePicker && (!dualMode || studioTab !== "Düzenleme") && (
              <SubtitleVideoPlayer
                video={previewVideo}
                cues={cues}
                selectedIndex={selectedIndex}
                previewSize={previewSize}
                previewContrast={previewContrast}
                busy={busy}
                overlayVisible={active && !toolReview && !(auditOpen && auditPreviewOpen) && !translationModalOpen && !toolbarMenuOpen && !timingToolsOpen && studioTab !== "Eşleştirme" && (studioTab !== "Düzenleme" || !videoCollapsed) && (studioTab !== "Senkron" || syncMode === "manual")}
                active={active}
                syncMode={studioTab === "Senkron"}
                showFineSeek={studioTab !== "Eşleştirme"}
                fps={fps || doc.fps}
                onPositionChange={setVideoPosition}
                seekRequest={videoSeekRequest}
                onPickVideo={() => void handlePickPreviewVideo(studioTab === "Eşleştirme")}
                onCloseVideo={handleClosePreviewVideo}
                onAudioTrackChange={setPreviewAudioOrdinal}
                onAudioTrackError={(error) => setStatus(`Hata: ${error}`)}
                onSelectCueIndex={setSelectedIndex}
                onFallbackTranscode={(token) => void handleFallbackTranscodePreview(token)}
                onSeekWindow={(token, startMs) => void handleSeekPreviewWindow(token, startMs)}
              />
            )}

            {filePicker && previewVideo && ((studioTab === "Düzenleme" && !dualMode && !videoCollapsed) ||
              (studioTab === "Senkron" && syncMode === "manual")) && (
              <div
                className="studio-vertical-splitter studio-video-splitter"
                role="separator"
                aria-orientation="horizontal"
                aria-label="Video önizleme yüksekliğini ayarla"
                tabIndex={0}
                title="Sürükleyin veya yukarı/aşağı ok tuşlarını kullanın. Çift tıklama yüksekliği sıfırlar."
                onDoubleClick={() => setVideoStageHeight(null)}
                onPointerDown={(event) => {
                  if (event.button !== 0 || !event.isPrimary) return;
                  const stage = event.currentTarget.previousElementSibling?.querySelector(".studio-video-stage");
                  if (!stage) return;
                  event.currentTarget.setPointerCapture(event.pointerId);
                  videoResizeStart.current = { y: event.clientY, height: stage.getBoundingClientRect().height };
                }}
                onPointerMove={(event) => {
                  const start = videoResizeStart.current;
                  if (!start || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
                  setVideoStageHeight(clampVideoStageHeight(start.height + event.clientY - start.y));
                }}
                onLostPointerCapture={() => { videoResizeStart.current = null; }}
                onKeyDown={(event) => {
                  if (event.key === "Home") {
                    event.preventDefault();
                    setVideoStageHeight(null);
                  }
                  if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
                  const stage = event.currentTarget.previousElementSibling?.querySelector(".studio-video-stage");
                  if (!stage) return;
                  event.preventDefault();
                  const step = event.key === "ArrowDown" ? 16 : -16;
                  setVideoStageHeight(clampVideoStageHeight(stage.getBoundingClientRect().height + step));
                }}
              />
            )}

            {filePicker && studioTab === "Senkron" && syncMode === "manual" && (
              <section className="sync-card studio-inline-shift" aria-label="Altyazıyı kaydır">
                    <h3>Altyazıyı kaydır</h3>
                    <div className="sync-inline-field"><span>Kaydırma kapsamı</span>
                      <select aria-label="Kaydırma kapsamı" value={shiftScope} disabled={busy} onChange={(e) => setShiftScope(e.target.value as typeof shiftScope)}>
                        <option value="all">Tüm altyazı</option><option value="selected">Etkin satır</option><option value="marked" disabled={markedShiftCount === 0}>Seçili satırlar ({markedShiftCount})</option><option value="following">Seçili ve sonraki satırlar</option>
                      </select>
                    </div>
                    <form className="studio-shift-form" onSubmit={handleShift}>
                      <div className="sync-inline-field">
                        <span>Adım</span>
                        <select aria-label="Kaydırma adımı" value={shiftStep} disabled={busy}
                          onChange={(event) => setShiftStep(Number(event.target.value))}>
                          {[50, 100, 500, 1000, 5000].map((step) => <option key={step} value={step}>{step} ms</option>)}
                        </select>
                      </div>
                      <div className="studio-shift-value">
                        <button type="button" disabled={busy} aria-label={`Kaydırma değerini ${shiftStep} ms azalt`}
                          title={`${shiftStep} ms azalt`} onClick={() => setShiftOffset(String((Number.isSafeInteger(shiftMs) ? shiftMs : 0) - shiftStep))}>−</button>
                        <input type="number" name="offset" step={1} placeholder="0" aria-label="Kaydırma (ms)"
                          value={shiftOffset} onChange={(event) => setShiftOffset(event.target.value)} required disabled={busy} />
                        <button type="button" disabled={busy} aria-label={`Kaydırma değerini ${shiftStep} ms artır`}
                          title={`${shiftStep} ms artır`} onClick={() => setShiftOffset(String((Number.isSafeInteger(shiftMs) ? shiftMs : 0) + shiftStep))}>+</button>
                      </div>
                      <button
                        type="submit"
                        className="release-primary"
                        disabled={busy || !canShift}
                        aria-label={canShift ? `${shiftLineCount} satırı ${shiftMs > 0 ? "+" : ""}${shiftMs} ms kaydır` : "Kaydır"}
                        title={canShift ? `${shiftLineCount} satırı ${shiftMs > 0 ? "+" : ""}${shiftMs} ms kaydır` : "Kaydır"}
                      >
                        Kaydır
                      </button>
                    </form>
                  </section>
            )}
            {filePicker && !dualMode && studioTab === "Düzenleme" && (
              <div className="studio-edit-inspector">
              <SubtitleCueEditor
                cue={activeCue}
                cueIndex={selectedIndex}
                busy={busy}
                parseTimestampMs={parseTimestampMs}
                translationActive={translationStatus.active}
                onTranslateCue={() => void handleTranslateSelectedCue()}
                onError={(msg) => setStatus(`Hata: ${msg}`)}
                onUpdateCue={(startMs, endMs, nextText) => {
                  const nextCues = cues.map((c, i) =>
                    i === selectedIndex ? { ...c, start: startMs, end: endMs, text: nextText } : c,
                  );
                  pushCues(nextCues);
                  setStatus(`Satır #${selectedIndex + 1} güncellendi.`);
                }}
                onInsertEmptyCue={(position) => {
                  if (!activeCue) return;
                  const insertAt = position === "before" ? selectedIndex : selectedIndex + 1;
                  const start = position === "before" ? Math.max(0, activeCue.start - 1500) : activeCue.end + 100;
                  const end = position === "before" ? Math.max(start + 1000, activeCue.start - 100) : start + 1500;
                  const nextCues = [
                    ...cues.slice(0, insertAt),
                    { start, end, text: "" },
                    ...cues.slice(insertAt),
                  ];
                  pushCues(nextCues);
                  setSelectedIndex(insertAt);
                  setReveal({ index: insertAt });
                  setStatus(position === "before" ? "Seçili satırın önüne boş satır eklendi." : "Seçili satırın sonrasına boş satır eklendi.");
                }}
                canDeleteCue={cues.length > 1}
                undoCount={undoStack.length}
                redoCount={redoStack.length}
                onUndo={handleUndo}
                onRedo={handleRedo}
                onDeleteCue={() => {
                  if (cues.length <= 1 || !activeCue) return;
                  const removedNo = selectedIndex + 1;
                  const nextCues = cues.filter((_, i) => i !== selectedIndex);
                  const nextIndex = Math.min(selectedIndex, nextCues.length - 1);
                  pushCues(nextCues);
                  setSelectedIndex(nextIndex);
                  setReveal({ index: nextIndex });
                  setStatus(`Satır #${removedNo} silindi.`);
                }}
              />
              {unifiedAuditItems.filter((item) => item.cueIndex === selectedIndex && item.fix).map((item) => (
                <div key={item.id} className="studio-cue-fix">
                  <span>{item.desc} · {item.nextPreview}</span>
                  <button type="button" disabled={busy} onClick={() => handleApplyAuditFixes([item])}>Öneriyi uygula</button>
                </div>
              ))}
              </div>
            )}
            {wideEditLayout && filePicker && !dualMode && studioTab === "Düzenleme" && (
              <section className="studio-edit-sidebar-tools" aria-label="Altyazı araçları">
                <div className="studio-edit-tool-buttons">
                  {([["kodlama", "Kodlama"], ["onceki", "Önceki Bölüm"], ["imza", "Toplu İmza"], ["word", "Word"]] as const).map(([tool, label]) => (
                    <button key={tool} type="button" disabled={busy || (tool === "kodlama" && selectionId === undefined)}
                      aria-expanded={auxTab === tool} onClick={() => {
                        const next = auxTab === tool ? "" : tool;
                        setAuxTab(next);
                        if (next) {
                          window.setTimeout(() => {
                            const card = document.querySelector<HTMLElement>(".studio-aux-card");
                            if (typeof card?.scrollIntoView === "function") {
                              card.scrollIntoView({ block: "nearest", behavior: "smooth" });
                            }
                            const col = card?.closest<HTMLElement>(".studio-video-column");
                            if (col) col.scrollTop = col.scrollHeight;
                          }, 30);
                        }
                      }}>
                      {label}
                    </button>
                  ))}
                </div>
                {editAuxPanel}
              </section>
            )}
            </div>
            {dualMode && (!filePicker || studioTab === "Düzenleme") && (
              <div>
              {filePicker && secondDoc && (
                <div className="studio-dual-col-head">
                  <h3 title={secondDoc.relative}>{secondDoc.relative}</h3>
                  <button
                    type="button"
                    className="studio-dual-close"
                    disabled={busy}
                    title="2. altyazıyı kapat ve tek sütuna dön"
                    onClick={handleCloseSecondaryInDual}
                  >
                    × Kapat
                  </button>
                </div>
              )}
              <VirtualizedSubtitleTable
                cues={secondCues}
                selectedIndex={secondIndex}
                reveal={secondReveal}
                onSelectIndex={setSecondIndex}
                onStartEditing={() => requestVideoSeek(videoPosition)}
                onUpdateCueText={(idx, text) =>
                  setSecondCues((prev) =>
                    prev.map((c, i) => (i === idx ? { ...c, text } : c)),
                  )
                }
                label="İkincil (referans) altyazı tablosu"
              />
              </div>
            )}
          </div>
        </div>
      )}





      {filePicker && studioTab === "Senkron" && syncMode === "batch" && (
        <div className="sync-dashboard" aria-busy={busy}>
          <section className="sync-card" aria-label="Toplu otomatik senkron">
            <div className="sync-card-head">
              <h3><FolderOpen size={15} aria-hidden="true" /> Toplu Otomatik Senkron</h3>
            </div>
            <div className="sync-card-body">
              <div className="sync-subblock">
                <div className="sync-subblock-head">
                  <span>Bir sezon klasöründeki tüm video ve altyazı çiftlerini arka arkaya analiz edip senkron kopyaları hazırlar.</span>
                </div>
                <div className="action-row">
                  <button type="button" className="release-primary" disabled={busy} onClick={() => void handleBatchAutoSync()}>
                    <FolderOpen size={13} aria-hidden="true" /> Klasörde toplu otomatik senkron
                  </button>
                </div>
              </div>
            </div>
          </section>
        </div>
      )}

      {filePicker && studioTab === "Senkron" && syncMode === "batch" && batchSyncReport && (
        <section className="release-data-panel studio-subpanel" aria-label="Toplu otomatik senkron raporu">
          <h2>Toplu Otomatik Senkron · {batchSyncReport.folder}</h2>
          <div className="action-row studio-subpanel-pad">
            <span>{batchSyncReport.readyCount} uygun öneri hazırlandı</span>
            {batchSyncReport.readyCount > 0 && (
              <button type="button" className="release-primary" disabled={busy || batchSelection.length === 0} onClick={() => void handlePublishBatchAutoSync()}>
                Seçili önerileri kaydet ({batchSelection.length})
              </button>
            )}
          </div>
          <table>
            <thead>
              <tr><th>Seç</th><th>Altyazı</th><th>Video</th><th>Durum</th><th>Ayrıntı</th></tr>
            </thead>
            <tbody>
              {batchSyncReport.items.map((item) => (
                <tr key={item.subtitleName}>
                  <td><input type="checkbox" aria-label={`${item.subtitleName} seç`}
                    disabled={busy || !item.stagedName} checked={batchSelection.includes(item.subtitleName)}
                    onChange={(event) => {
                      const checked = event.target.checked;
                      setBatchSelection((selection) => checked ? [...selection, item.subtitleName] : selection.filter((name) => name !== item.subtitleName));
                    }} /></td>
                  <td>{item.subtitleName}</td>
                  <td>{item.videoName}</td>
                  <td><strong>{item.state}</strong></td>
                  <td>{item.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}


      </div>
      {filePicker && <footer className="release-studio-footer">
        <span className="studio-footer-meta">
          {pairingTab
            ? (pairingPreview ? `${pairingPreview.rows.length} dosya · ${pairingPreview.readyMoves} eşleşmeye hazır` : "Eşleştirme kaynağı seçilmedi")
            : (doc ? `${cues.length} satır · ${cues === doc.cues ? "Kaynakla aynı" : "Kaynakta kaydedilmemiş değişiklikler"}` : "Altyazı dosyası seçilmedi")}
        </span>
        <div className="action-row">
          {pairingTab ? (
            <>
              <button type="button" disabled={busy || !pairingPreview} onClick={() => void handlePreviewPairing(false, {}, undefined, undefined, true)}>Listeyi temizle</button>
              <button type="button" disabled={busy || !pairingPreview} onClick={() => void handlePreviewPairing(false)}>Planı yenile</button>
              <button type="button" className="release-primary" disabled={busy || !pairingPreview || pairingPreview.readyMoves === 0} onClick={() => void handleApplyPairing()}>
                Eşleştirmeyi uygula ({pairingPreview?.readyMoves ?? 0})
              </button>
            </>
          ) : (
            <>
              <button type="button" className="release-primary" onClick={() => setConfirmInPlaceSave(true)}
                title="Kaynak SRT dosyasına kaydet"
                disabled={busy || doc?.format !== "SRT" || selectionId === undefined || confirmInPlaceSave}>
                <Save size={13} aria-hidden="true" /> Kaydet
              </button>
              {confirmInPlaceSave && (
                <>
                  <span>{outputEncoding ? `Kaynak dosya ${outputEncoding} kodlamasıyla güncellensin mi?` : "Kaynak dosya yerinde güncellensin mi?"}</span>
                  <button type="button" onClick={() => void handleSaveInPlaceConfirmed()} disabled={busy}>
                    Onayla ve üzerine yaz
                  </button>
                  <button type="button" onClick={() => setConfirmInPlaceSave(false)} disabled={busy}>
                    Vazgeç
                  </button>
                </>
              )}
              <button type="button" onClick={handleSaveVersioned} disabled={busy || !doc}
                title="Kaynak klasöründe yeni sürümlü SRT oluştur"><Check size={14} aria-hidden="true" /> Farklı Kaydet</button>
              {activeMkvBridge && doc && onReturnSubtitleToMkv && (
                <button
                  type="button"
                  className="mkv-teal-btn"
                  disabled={busy}
                  title={`Düzenlenen altyazıyı kaydet ve ${activeMkvBridge.mkvFileName} için MKV Merkezi'ne geri gönder`}
                  onClick={() => void handleReturnToMkv()}
                >
                  MKV’ye geri göm
                </button>
              )}
              {!activeMkvBridge && embeddedMkvTarget && doc && selectionId !== undefined && (
                <button
                  type="button"
                  className="mkv-teal-btn"
                  disabled={busy}
                  title={`Düzenlenen gömülü altyazıyı doğrudan ${embeddedMkvTarget} içine göm`}
                  onClick={() => void handleEmbedDirectToMkv()}
                >
                  MKV’ye göm
                </button>
              )}
            </>
          )}
        </div>
        {!timingToolsOpen && (status || busy) && <FeedbackNotice tone={showStatus ? status?.startsWith("Uyarı:") ? "warning" : "error" : busy ? "progress" : undefined}>{status || "Altyazı işlemi devam ediyor…"}</FeedbackNotice>}
      </footer>}

      {toolReview && <SubtitleFixReview title={toolReview.title} cues={toolReview.source}
        items={toolReview.items} busy={busy} onClose={() => setToolReview(undefined)}
        onApplyFixes={(approved) => {
          if (cues !== toolReview.source) {
            setStatus("Hata: Altyazı önizleme sırasında değişti. Düzeltme önerilerini yeniden oluşturun.");
            return;
          }
          const { nextCues, changes } = applyAuditFixesToCues(cues, approved);
          if (changes.length > 0) pushCues(nextCues);
          setStatus(`${changes.length} satıra düzeltme uygulandı.`);
        }} />}

      {filePicker && studioTab === "Senkron" && syncMode === "manual" && timingToolsOpen && doc && (
        <div className="studio-timing-overlay">
          <section className="sync-card sync-timing-tools" key={selectionId} role="dialog"
            aria-modal="true" aria-label="Gelişmiş senkron" onKeyDown={(event) => {
              if (event.key === "Escape") { event.stopPropagation(); setTimingToolsOpen(false); }
            }}>

            <div className="sync-card-head">
              <h3><Clock size={15} aria-hidden="true" /> Gelişmiş senkron</h3>
              <button type="button" autoFocus onClick={() => setTimingToolsOpen(false)}>Kapat</button>
            </div>
            <div className="sync-card-body">
              <MultiPointSync cue={cues[selectedIndex]} videoPosition={videoPosition}
                hasVideo={Boolean(previewVideo)} busy={busy} onError={(message) => setStatus(`Hata: ${message}`)}
                onPreview={(points) => {
                  try {
                    const proposed = syncWithPoints(cues, points);
                    setTimingToolsOpen(false);
                    reviewChanges("Çok Noktalı Senkron Önizlemesi", proposed, "timing", "Satırı senkron noktalarına göre zamanla");
                  } catch (error) { setStatus(`Hata: ${extractError(error)}`); }
                }} />
              <details className="sync-advanced-details">
                <summary>Dalga formu</summary>
                {waveformPanel}
              </details>
                  <div className="sync-subblock">
                    <div className="sync-subblock-head">
                      <strong><Gauge size={13} aria-hidden="true" /> FPS dönüştür</strong>
                      <span>25 fps ↔ 23.976 fps gibi kare hızı farkından doğan kademeli kaymayı düzeltir.</span>
                    </div>
                    <form className="action-row" onSubmit={handleFpsConvert}>
                      <label className="sync-inline-field">Kaynak FPS <input name="sourceFps" list="sync-fps-options" defaultValue={doc.fps || fps} required disabled={busy} /></label>
                      <label className="sync-inline-field">Hedef FPS <input name="targetFps" list="sync-fps-options" placeholder="23.976" required disabled={busy} /></label>
                      <datalist id="sync-fps-options">{["24000/1001", "24", "25", "30000/1001", "30", "50", "60000/1001", "60"].map((v) => <option key={v} value={v} />)}</datalist>
                      <button type="submit" disabled={busy}>Dönüştür</button>
                    </form>
                  </div>

                  <details className="sync-advanced-details">
                    <summary>İki noktayla hizala (İleri düzey)</summary>
                    <p className="sync-empty-hint">Altyazının başından ve sonundan iki satırı, videodaki konuşma başlangıçlarıyla eşleştirin.</p>
                    <form className="sync-two-point-grid" onSubmit={handleTwoPoints}>
                      <div className="sync-anchor-field"><label>İlk kaynak (ms)<input type="number" name="sourceFirst" min={0} step={1} required disabled={busy} /></label>
                        <button type="button" disabled={busy || !Boolean(activeCue)} onClick={(e) => {
                          const input = e.currentTarget.form?.elements.namedItem("sourceFirst");
                          if (input instanceof HTMLInputElement) input.value = String(activeCue?.start ?? 0);
                        }}>Satır başlangıcını al</button></div>
                      <div className="sync-anchor-field"><label>İlk hedef (ms)<input type="number" name="targetFirst" min={0} step={1} required disabled={busy} /></label>
                        <button type="button" disabled={busy || !Boolean(previewVideo)} onClick={(e) => {
                          const input = e.currentTarget.form?.elements.namedItem("targetFirst");
                          if (input instanceof HTMLInputElement) input.value = String(videoPosition ?? 0);
                        }}>Video konumunu al</button></div>
                      <div className="sync-anchor-field"><label>İkinci kaynak (ms)<input type="number" name="sourceLast" min={0} step={1} required disabled={busy} /></label>
                        <button type="button" disabled={busy || !Boolean(activeCue)} onClick={(e) => {
                          const input = e.currentTarget.form?.elements.namedItem("sourceLast");
                          if (input instanceof HTMLInputElement) input.value = String(activeCue?.start ?? 0);
                        }}>Satır başlangıcını al</button></div>
                      <div className="sync-anchor-field"><label>İkinci hedef (ms)<input type="number" name="targetLast" min={0} step={1} required disabled={busy} /></label>
                        <button type="button" disabled={busy || !Boolean(previewVideo)} onClick={(e) => {
                          const input = e.currentTarget.form?.elements.namedItem("targetLast");
                          if (input instanceof HTMLInputElement) input.value = String(videoPosition ?? 0);
                        }}>Video konumunu al</button></div>
                      <button type="submit" disabled={busy}>İki noktayla hizala</button>
                    </form>
                  </details>
              {status && <FeedbackNotice tone={showStatus ? status.startsWith("Uyarı:") ? "warning" : "error" : busy ? "progress" : undefined}>{status}</FeedbackNotice>}
            </div>
          </section>
        </div>
      )}

      <TranslationConnectionModal
        open={translationModalOpen}
        sessionStatus={translationStatus}
        onClose={() => setTranslationModalOpen(false)}
        onUpdated={(next, msg) => {
          setTranslationStatus(next);
          setStatus(msg);
        }}
      />
      {seasonSummary && <FeedbackNotice role="status">{seasonSummary}</FeedbackNotice>}
      {!filePicker && status && <FeedbackNotice className="studio-work-status" role="status" tone={showStatus ? status.startsWith("Uyarı:") ? "warning" : "error" : busy ? "progress" : undefined}>{status}</FeedbackNotice>}
    </section>
  );
}
