import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ArrowDownToLine, ArrowLeftRight, ArrowUpFromLine, Copy, FilePlus2, FileText, Film, Languages, Plug, RotateCcw, RotateCw, Save, SkipForward, Square } from "lucide-react";
import {
  openDroppedSubtitle,
  openSelectedSubtitle,
  saveTranslatedSubtitleAs,
  selectStudioPreviewVideo,
  switchSelectedSubtitleBatchItem,
  translateSubtitleCuesSession,
  type StudioVideoPreviewDto,
  type SubtitleCue,
  type SubtitleExportFormat,
  type SubtitleOutputEncoding,
  type TranslationProviderId,
  type TranslationSessionStatusDto,
} from "./services/native";
import SubtitleVideoPlayer from "./SubtitleVideoPlayer";
import NativeDrop from "./NativeDrop";
import { FeedbackNotice } from "./FeedbackNotice";

const LANG_LABELS: Record<string, string> = {
  tr: "Türkçe",
  en: "İngilizce",
  de: "Almanca",
  fr: "Fransızca",
  es: "İspanyolca",
  it: "İtalyanca",
};

const PROVIDER_LABELS: Record<TranslationProviderId, string> = {
  gemini: "Gemini",
  microsoft_translator: "Microsoft Translator",
  deepl: "DeepL",
};

interface TranslatorSession {
  id: string;
  name: string;
  cues: SubtitleCue[];
  drafts: Record<number, string>;
  previewVideo?: StudioVideoPreviewDto;
}

const EXPORT_FORMAT_LABELS: Record<SubtitleExportFormat, string> = {
  srt: "SRT",
  vtt: "VTT",
  ass: "ASS",
  ssa: "SSA",
  sub: "SUB",
  sbv: "SBV",
  lrc: "LRC",
  ttml: "TTML",
  txt: "TXT",
};

const EXPORT_ENCODING_LABELS: Record<SubtitleOutputEncoding, string> = {
  "utf-8": "UTF-8",
  "utf-8-sig": "UTF-8 BOM",
  cp1254: "Windows-1254 (Türkçe)",
  "utf-16le": "UTF-16 LE",
  "utf-16be": "UTF-16 BE",
};

function formatMs(ms: number): string {
  const safe = Math.max(0, Math.round(ms));
  const h = Math.floor(safe / 3_600_000);
  const m = Math.floor((safe % 3_600_000) / 60_000);
  const s = Math.floor((safe % 60_000) / 1_000);
  const rem = safe % 1_000;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(rem).padStart(3, "0")}`;
}

function parseSrtTimeToMs(ts: string): number {
  const m = ts.trim().match(/^(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})$/);
  if (!m) return 0;
  return (Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3])) * 1000 + Number(m[4].padEnd(3, "0"));
}

function parseSrtCues(raw: string): SubtitleCue[] {
  const normalized = raw.replace(/^\uFEFF/, "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  const blocks = normalized.split(/\n{2,}/);
  const out: SubtitleCue[] = [];
  for (const block of blocks) {
    const lines = block.split("\n").map((l) => l.trimEnd());
    const timingIdx = lines.findIndex((l) => l.includes("-->"));
    if (timingIdx < 0) continue;
    const parts = lines[timingIdx].split("-->").map((s) => s.trim().split(/\s+/)[0]);
    if (parts.length < 2) continue;
    const start = parseSrtTimeToMs(parts[0]);
    const end = parseSrtTimeToMs(parts[1]);
    const text = lines.slice(timingIdx + 1).join("\n").trim();
    if (!text) continue;
    out.push({ start, end, text });
  }
  return out;
}

function balanceTwoLines(raw: string): string {
  const parts = raw
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  if (parts.length <= 2) return parts.join("\n");

  // Join all parts into one flat sentence, then split once near the middle word
  // boundary so merged reference lines never sprawl into 3-4 cramped lines.
  const joined = parts.join(" ").replace(/\s+/g, " ").trim();
  const words = joined.split(" ");
  if (words.length < 2) return joined;

  const targetMid = joined.length / 2;
  let bestIdx = 1;
  let bestDiff = Infinity;
  let running = 0;
  for (let i = 0; i < words.length - 1; i += 1) {
    running += words[i].length + (i > 0 ? 1 : 0);
    const diff = Math.abs(running - targetMid);
    if (diff < bestDiff) {
      bestDiff = diff;
      bestIdx = i + 1;
    }
  }
  return `${words.slice(0, bestIdx).join(" ")}\n${words.slice(bestIdx).join(" ")}`;
}

function matchReferenceByTimestamp(
  targetCues: SubtitleCue[],
  refCues: SubtitleCue[],
): { drafts: Record<number, string>; refTimes: Record<number, { start: number; end: number }>; matched: number; merged: number } {
  // Assign each reference cue to its single best overlapping target cue so no
  // reference line is ever duplicated across multiple target rows. Multiple
  // reference cues whose best owner is the same target row are still merged.
  const buckets = new Map<number, SubtitleCue[]>();
  let tStart = 0;

  for (let j = 0; j < refCues.length; j += 1) {
    const r = refCues[j];
    const rDur = Math.max(1, r.end - r.start);
    const rMid = (r.start + r.end) / 2;

    while (tStart < targetCues.length && targetCues[tStart].end < r.start - 600) {
      tStart += 1;
    }

    let bestTarget = -1;
    let bestOverlap = 0;
    let bestDist = Infinity;

    for (let i = tStart; i < targetCues.length; i += 1) {
      const t = targetCues[i];
      if (t.start > r.end + 600) break;

      const ov = Math.min(t.end, r.end) - Math.max(t.start, r.start);
      if (ov > 0) {
        const tDur = Math.max(1, t.end - t.start);
        const minReq = Math.max(120, Math.min(tDur, rDur) * 0.15);
        if (ov >= minReq) {
          if (ov > bestOverlap) {
            bestOverlap = ov;
            bestTarget = i;
          }
          continue;
        }
      }

      if (bestOverlap === 0) {
        const tMid = (t.start + t.end) / 2;
        const dist = Math.abs(tMid - rMid);
        if (dist <= 600 && dist < bestDist) {
          bestDist = dist;
          bestTarget = i;
        }
      }
    }

    if (bestTarget >= 0) {
      const list = buckets.get(bestTarget);
      if (list) list.push(r);
      else buckets.set(bestTarget, [r]);
    }
  }

  const result: Record<number, string> = {};
  const refTimes: Record<number, { start: number; end: number }> = {};
  let matched = 0;
  let merged = 0;

  buckets.forEach((list, idx) => {
    const raw = list.map((o) => o.text.trim()).filter(Boolean).join("\n");
    if (!raw) return;
    result[idx] = balanceTwoLines(raw);
    refTimes[idx] = {
      start: list[0].start,
      end: list[list.length - 1].end,
    };
    matched += 1;
    if (list.length > 1) merged += 1;
  });

  return { drafts: result, refTimes, matched, merged };
}

function calcCps(text: string, startMs: number, endMs: number): number {
  const durMs = endMs - startMs;
  if (durMs <= 0) return 0;
  const plain = text.replace(/<[^>]+>/g, "").replace(/\{[^}]+\}/g, "").replace(/\s+/g, " ").trim();
  if (!plain) return 0;
  return plain.length / (durMs / 1000);
}

const ROW_HEIGHT_ESTIMATE = 52;
const ROW_OVERSCAN = 12;

interface TranslatorRowProps {
  idx: number;
  cue: SubtitleCue;
  refTime?: { start: number; end: number };
  hasRef: boolean;
  showCps: boolean;
  trVal: string;
  isSelected: boolean;
  busy: boolean;
  registerTextarea: (idx: number, el: HTMLTextAreaElement | null) => void;
  onSelect: (idx: number) => void;
  onKeyDown: (e: KeyboardEvent<HTMLTextAreaElement>, idx: number) => void;
  onChangeDraft: (idx: number, val: string) => void;
  onTranslateRow: (idx: number) => void;
  onPushLastLineDown: (idx: number) => void;
  onPushFirstLineUp: (idx: number) => void;
  canPushDown: boolean;
  canPushUp: boolean;
}

function countExplicitLines(text: string): number {
  if (!text) return 1;
  let lines = 1;
  for (let i = 0; i < text.length; i += 1) {
    if (text.charCodeAt(i) === 10) lines += 1;
    if (lines >= 4) return 4;
  }
  return lines;
}

const TranslatorRow = memo(function TranslatorRow({
  idx,
  cue,
  refTime,
  hasRef,
  showCps,
  trVal,
  isSelected,
  busy,
  registerTextarea,
  onSelect,
  onKeyDown,
  onChangeDraft,
  onTranslateRow,
  onPushLastLineDown,
  onPushFirstLineUp,
  canPushDown,
  canPushUp,
}: TranslatorRowProps) {
  const localRef = useRef<HTMLTextAreaElement | null>(null);
  const isTranslated = trVal.trim().length > 0;
  const startLabel = useMemo(() => formatMs(cue.start), [cue.start]);
  const endLabel = useMemo(() => formatMs(cue.end), [cue.end]);
  const cps = useMemo(
    () => calcCps(trVal || cue.text, cue.start, cue.end),
    [trVal, cue.text, cue.start, cue.end],
  );
  const origLines = useMemo(() => countExplicitLines(cue.text), [cue.text]);
  const rows = useMemo(
    () => Math.min(4, Math.max(2, origLines, countExplicitLines(trVal))),
    [origLines, trVal],
  );
  const minPx = 42;
  const cpsColor = cps > 25 ? "#b91c1c" : cps > 20 ? "#b45309" : "var(--text-muted)";

  useLayoutEffect(() => {
    const el = localRef.current;
    if (!el) return;
    el.style.height = "auto";
    const clamped = Math.min(96, Math.max(minPx, el.scrollHeight + 2));
    el.style.height = `${clamped}px`;
  }, [trVal, minPx]);

  const setRefs = useCallback(
    (el: HTMLTextAreaElement | null) => {
      localRef.current = el;
      registerTextarea(idx, el);
    },
    [idx, registerTextarea],
  );

  const rowClassName = [
    "translator-row",
    isTranslated ? "is-translated" : "",
    isSelected ? "is-selected" : "",
  ].filter(Boolean).join(" ");

  return (
    <tr
      className={rowClassName}
      onClick={() => onSelect(idx)}
      style={{
        borderTop: "1px solid var(--border-subtle)",
        background: isSelected ? "var(--bg-accent-soft, rgba(15, 118, 110, 0.08))" : undefined,
      }}
    >
      <td style={{ padding: "3px 3px", verticalAlign: "middle", fontSize: "calc(11px * var(--font-scale))", color: "var(--text-muted)" }}>
        {idx + 1}
      </td>
      <td style={{ padding: "3px 2px", verticalAlign: "middle", fontSize: hasRef ? "calc(9.8px * var(--font-scale))" : "calc(10.5px * var(--font-scale))", color: "var(--text-muted)", whiteSpace: "nowrap" }}>
        <div>{startLabel}</div>
        <div>{endLabel}</div>
      </td>
      {showCps && (
        <td style={{ padding: "3px 2px", verticalAlign: "middle", textAlign: "center", fontSize: "calc(10.8px * var(--font-scale))", fontWeight: cps > 20 ? 700 : 400, color: cpsColor }}>
          {cps > 0 ? cps.toFixed(1) : "—"}
        </td>
      )}
      <td style={{ padding: "5px 6px", verticalAlign: "middle", fontSize: hasRef ? "calc(11.3px * var(--font-scale))" : "calc(12px * var(--font-scale))", lineHeight: 1.3, whiteSpace: "pre-wrap", overflowWrap: "anywhere", color: "var(--text-primary)" }}>
        {cue.text}
      </td>
      {hasRef && (
        <td
          title={refTime ? `Karşılaştırılan altyazı zamanı: ${formatMs(refTime.start)} → ${formatMs(refTime.end)}` : undefined}
          style={{
            padding: "3px 2px",
            verticalAlign: "middle",
            textAlign: "right",
            fontSize: "calc(9.8px * var(--font-scale))",
            lineHeight: 1.25,
            color: "#d97706",
            whiteSpace: "nowrap",
          }}
        >
          {refTime ? (
            <>
              <div>{formatMs(refTime.start)}</div>
              <div>{formatMs(refTime.end)}</div>
            </>
          ) : (
            <span style={{ color: "var(--text-muted)" }}>—</span>
          )}
        </td>
      )}
      <td style={{ padding: "4px 5px", verticalAlign: "middle" }}>
        <textarea
          ref={setRefs}
          rows={rows}
          aria-label={`${idx + 1}. satır çevirisi`}
          spellCheck={false}
          className={isTranslated ? "translator-cue-input is-translated" : "translator-cue-input"}
          value={trVal}
          disabled={busy}
          placeholder="Çeviri yazın…"
          onFocus={() => onSelect(idx)}
          onKeyDown={(e) => onKeyDown(e, idx)}
          onChange={(e) => onChangeDraft(idx, e.target.value)}
          style={{
            display: "block",
            margin: 0,
            width: "100%",
            minHeight: minPx,
            boxSizing: "border-box",
            resize: "vertical",
            fontFamily: "inherit",
            fontSize: hasRef ? "calc(11.3px * var(--font-scale))" : "calc(12px * var(--font-scale))",
            lineHeight: 1.3,
            padding: "4px 6px",
            borderRadius: 5,
            border: "1px solid var(--border-subtle)",
            overflowY: "auto",
          }}
        />
      </td>
      <td style={{ padding: "3px 5px", verticalAlign: "middle", textAlign: "center", overflow: "hidden" }}>
        <div style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
          <div style={{ display: "inline-flex", flexDirection: "column", gap: 2 }}>
            <button
              type="button"
              disabled={busy || !canPushUp || !isTranslated}
              title="İlk dizeyi bir üst satırın sonuna taşı"
              aria-label="İlk dizeyi yukarı taşı"
              onClick={(e) => {
                e.stopPropagation();
                onPushFirstLineUp(idx);
              }}
              style={{
                width: 22,
                height: 19,
                padding: 0,
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                borderRadius: 4,
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-card-alt)",
              }}
            >
              <ArrowUpFromLine size={11} aria-hidden="true" />
            </button>
            <button
              type="button"
              disabled={busy || !canPushDown || !isTranslated}
              title="Son dizeyi bir alt satırın başına taşı"
              aria-label="Son dizeyi aşağı taşı"
              onClick={(e) => {
                e.stopPropagation();
                onPushLastLineDown(idx);
              }}
              style={{
                width: 22,
                height: 19,
                padding: 0,
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                borderRadius: 4,
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-card-alt)",
              }}
            >
              <ArrowDownToLine size={11} aria-hidden="true" />
            </button>
          </div>
          <button
            type="button"
            disabled={busy}
            title={`${idx + 1}. satırı çevir`}
            aria-label={`${idx + 1}. satırı çevir`}
            onClick={(e) => {
              e.stopPropagation();
              onTranslateRow(idx);
            }}
            style={{
              height: 28,
              padding: "0 8px",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 3,
              fontSize: "calc(11px * var(--font-scale))",
              fontWeight: 600,
              whiteSpace: "nowrap",
              borderRadius: 6,
              border: "1px solid var(--border-subtle)",
              background: "var(--bg-card-alt)",
            }}
          >
            <Languages size={12} aria-hidden="true" />
            <span>Çevir</span>
          </button>
        </div>
      </td>
    </tr>
  );
});

interface Props {
  active?: boolean;
  overlaySuppressed?: boolean;
  translationStatus: TranslationSessionStatusDto;
  onOpenProviderModal: () => void;
  onStatus: (msg: string) => void;
}

function SubtitleTranslatorMode({
  active = false,
  overlaySuppressed = false,
  translationStatus,
  onOpenProviderModal,
  onStatus,
}: Props) {
  const [sessions, setSessions] = useState<TranslatorSession[]>([]);
  const [activeId, setActiveId] = useState<string>("");
  const [targetLang, setTargetLang] = useState("tr");
  const [exportFormat, setExportFormat] = useState<SubtitleExportFormat>("srt");
  const [exportEncoding, setExportEncoding] = useState<SubtitleOutputEncoding>("utf-8");
  const [undoById, setUndoById] = useState<Record<string, Array<Record<number, string>>>>({});
  const [redoById, setRedoById] = useState<Record<string, Array<Record<number, string>>>>({});
  const [activeIndex, setActiveIndex] = useState(0);
  const [filter, setFilter] = useState<"all" | "empty" | "done">("all");
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [batchProgress, setBatchProgress] = useState<string>();
  const [confirmClear, setConfirmClear] = useState(false);
  const [notice, setNotice] = useState<string>();
  const [lastRefById, setLastRefById] = useState<Record<string, { name: string; cues: SubtitleCue[]; offsetMs: number }>>({});
  const [refTimesById, setRefTimesById] = useState<Record<string, Record<number, { start: number; end: number }>>>({});
  const [swappedById, setSwappedById] = useState<Record<string, boolean>>({});
  const [showCps, setShowCps] = useState<boolean>(() => {
    try {
      const saved = window.localStorage.getItem("mediasist.translator.showCps");
      return saved === null ? true : saved === "1";
    } catch {
      return true;
    }
  });
  const [showVideo, setShowVideo] = useState(false);
  const [previewVideo, setPreviewVideo] = useState<StudioVideoPreviewDto>();
  const [videoSeekRequest, setVideoSeekRequest] = useState<{ seq: number; ms: number; autoPlay?: boolean }>();
  const cancelRef = useRef(false);
  const openInputRef = useRef<HTMLInputElement | null>(null);
  const refInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRefs = useRef<Map<number, HTMLTextAreaElement>>(new Map());
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const scrollRafRef = useRef<number | null>(null);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewportHeight, setViewportHeight] = useState(520);

  const current = useMemo(
    () => sessions.find((s) => s.id === activeId) ?? sessions[0],
    [sessions, activeId],
  );
  const cues = current?.cues ?? [];
  const drafts = current?.drafts ?? {};
  const undoStack = current ? (undoById[current.id] ?? []) : [];
  const redoStack = current ? (redoById[current.id] ?? []) : [];
  const previewCues = useMemo(
    () => (showVideo ? cues.map((c, i) => ((drafts[i] ?? "").trim() ? { ...c, text: drafts[i] } : c)) : []),
    [showVideo, cues, drafts],
  );
  const tableColSpan = 5 + (showCps ? 1 : 0) + (current && lastRefById[current.id] ? 1 : 0);

  const translatedCount = useMemo(() => {
    let count = 0;
    for (const key in drafts) {
      const idx = Number(key);
      if (idx >= 0 && idx < cues.length && drafts[idx]?.trim()) count += 1;
    }
    return count;
  }, [cues.length, drafts]);
  const emptyCount = cues.length - translatedCount;
  const pct = cues.length > 0 ? Math.round((translatedCount / cues.length) * 100) : 0;

  const visibleIndices = useMemo(() => {
    const q = query.trim().toLowerCase();
    const out: number[] = [];
    for (let i = 0; i < cues.length; i += 1) {
      const tr = drafts[i];
      const hasTr = tr !== undefined && tr.trim().length > 0;
      if (filter === "empty" && hasTr) continue;
      if (filter === "done" && !hasTr) continue;
      if (q) {
        const hay = tr ? `${cues[i].text}\n${tr}`.toLowerCase() : cues[i].text.toLowerCase();
        if (!hay.includes(q)) continue;
      }
      out.push(i);
    }
    return out;
  }, [cues, drafts, filter, query]);

  useEffect(() => {
    if (!active) return;
    const el = scrollContainerRef.current;
    if (!el) return;
    const updateSize = () => setViewportHeight(el.clientHeight || 520);
    updateSize();
    if (typeof ResizeObserver !== "undefined") {
      const ro = new ResizeObserver(updateSize);
      ro.observe(el);
      return () => ro.disconnect();
    }
    window.addEventListener("resize", updateSize);
    return () => window.removeEventListener("resize", updateSize);
  }, [active, current?.id]);

  useEffect(() => {
    setScrollTop(0);
    if (scrollContainerRef.current) scrollContainerRef.current.scrollTop = 0;
  }, [current?.id, filter, query]);

  useEffect(() => () => {
    if (scrollRafRef.current !== null) window.cancelAnimationFrame(scrollRafRef.current);
  }, []);

  const handleTableScroll = useCallback(() => {
    if (scrollRafRef.current !== null) return;
    scrollRafRef.current = window.requestAnimationFrame(() => {
      scrollRafRef.current = null;
      const el = scrollContainerRef.current;
      if (el) setScrollTop(el.scrollTop);
    });
  }, []);

  const totalVisible = visibleIndices.length;
  const startPos = Math.max(0, Math.floor(scrollTop / ROW_HEIGHT_ESTIMATE) - ROW_OVERSCAN);
  const visibleCount = Math.ceil(viewportHeight / ROW_HEIGHT_ESTIMATE) + ROW_OVERSCAN * 2;
  const endPos = Math.min(totalVisible, startPos + visibleCount);
  const topSpacerHeight = startPos * ROW_HEIGHT_ESTIMATE;
  const bottomSpacerHeight = Math.max(0, (totalVisible - endPos) * ROW_HEIGHT_ESTIMATE);
  const windowedIndices = useMemo(
    () => (active ? visibleIndices.slice(startPos, endPos) : []),
    [active, visibleIndices, startPos, endPos],
  );

  const registerTextarea = useCallback((idx: number, el: HTMLTextAreaElement | null) => {
    if (el) textareaRefs.current.set(idx, el);
    else textareaRefs.current.delete(idx);
  }, []);

  const activeIdRef = useRef<string>("");
  activeIdRef.current = current?.id ?? "";

  const handleChangeDraft = useCallback((idx: number, val: string) => {
    const targetId = activeIdRef.current;
    if (!targetId) return;
    setSessions((list) =>
      list.map((s) => {
        if (s.id !== targetId) return s;
        if (!val) {
          if (!(idx in s.drafts)) return s;
          const copy = { ...s.drafts };
          delete copy[idx];
          return { ...s, drafts: copy };
        }
        if (s.drafts[idx] === val) return s;
        return { ...s, drafts: { ...s.drafts, [idx]: val } };
      }),
    );
  }, []);

  const handleSelectRow = useCallback((idx: number) => {
    setActiveIndex(idx);
    const cue = cues[idx];
    if (showVideo && previewVideo && cue) {
      setVideoSeekRequest((prev) => ({ seq: (prev?.seq ?? 0) + 1, ms: cue.start, autoPlay: false }));
    }
  }, [cues, showVideo, previewVideo]);

  function toggleCpsColumn() {
    setShowCps((prev) => {
      const next = !prev;
      try { window.localStorage.setItem("mediasist.translator.showCps", next ? "1" : "0"); } catch { /* ignore */ }
      onStatus(next ? "K/s sütunu gösteriliyor." : "K/s sütunu gizlendi.");
      return next;
    });
  }

  async function handlePickTranslatorVideo() {
    try {
      const picked = await selectStudioPreviewVideo();
      setPreviewVideo(picked);
      setShowVideo(true);
      if (activeId) {
        setSessions((prev) => prev.map((s) => (s.id === activeId ? { ...s, previewVideo: picked } : s)));
      }
      onStatus(`Video önizleme açıldı: ${picked.fileName}`);
    } catch (err) {
      const msg = typeof err === "object" && err && "message" in err ? String(err.message) : "Video açılamadı.";
      if (!msg.toLocaleLowerCase("tr-TR").includes("iptal")) {
        setNotice(`Hata: ${msg}`);
        onStatus(`Hata: ${msg}`);
      }
    }
  }

  function updateCurrentDrafts(nextDrafts: Record<number, string>) {
    if (!current) return;
    setSessions((list) =>
      list.map((s) => (s.id === current.id ? { ...s, drafts: nextDrafts } : s)),
    );
  }

  function commitDrafts(next: Record<number, string>) {
    if (!current) return;
    setUndoById((u) => ({
      ...u,
      [current.id]: [...(u[current.id] ?? []).slice(-49), drafts],
    }));
    setRedoById((r) => ({ ...r, [current.id]: [] }));
    updateCurrentDrafts(next);
  }

  function handleUndo() {
    if (!current || undoStack.length === 0) return;
    const prev = undoStack[undoStack.length - 1];
    setUndoById((u) => ({ ...u, [current.id]: undoStack.slice(0, -1) }));
    setRedoById((r) => ({ ...r, [current.id]: [...redoStack.slice(-49), drafts] }));
    updateCurrentDrafts(prev);
  }

  function handleRedo() {
    if (!current || redoStack.length === 0) return;
    const next = redoStack[redoStack.length - 1];
    setRedoById((r) => ({ ...r, [current.id]: redoStack.slice(0, -1) }));
    setUndoById((u) => ({ ...u, [current.id]: [...undoStack.slice(-49), drafts] }));
    updateCurrentDrafts(next);
  }

  async function handleAddFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    const added: TranslatorSession[] = [];
    for (const file of Array.from(fileList)) {
      try {
        const text = await file.text();
        const parsed = parseSrtCues(text);
        if (parsed.length === 0) continue;
        added.push({
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
          name: file.name,
          cues: parsed,
          drafts: {},
        });
      } catch {
        // Skip unreadable files
      }
    }
    const show = (msg: string) => {
      setNotice(msg);
      onStatus(msg);
    };
    if (added.length === 0) {
      show("Seçilen SRT dosyalarında geçerli altyazı satırı bulunamadı.");
      return;
    }
    setSessions((prev) => [...prev, ...added]);
    setActiveId(added[0].id);
    setActiveIndex(0);
    setFilter("all");
    setQuery("");
    show(
      added.length === 1
        ? `${added[0].name} açıldı (${added[0].cues.length} satır).`
        : `${added.length} altyazı dosyası eklendi.`,
    );
  }

  async function handleOpenNativeSource(dropId?: number) {
    setBusy(true);
    if (dropId !== undefined) {
      const loadingMsg = "Bırakılan kaynak (SRT / MKV / Klasör / ZIP / RAR) açılıyor…";
      setNotice(loadingMsg);
      onStatus(loadingMsg);
    }
    try {
      const opened = dropId !== undefined
        ? await openDroppedSubtitle(dropId)
        : await openSelectedSubtitle();
      if (opened.previewVideo) {
        setPreviewVideo(opened.previewVideo);
        setShowVideo(true);
      }
      const added: TranslatorSession[] = [];
      const batch = opened.availableFiles ?? [];
      const firstSession: TranslatorSession = {
        id: `${Date.now()}-0-${Math.random().toString(36).slice(2, 7)}`,
        name: batch[0] || opened.document.relative,
        cues: opened.document.cues,
        drafts: {},
        previewVideo: opened.previewVideo,
      };
      added.push(firstSession);
      for (let i = 1; i < batch.length; i += 1) {
        try {
          const item = await switchSelectedSubtitleBatchItem(i);
          added.push({
            id: `${Date.now()}-${i}-${Math.random().toString(36).slice(2, 7)}`,
            name: batch[i] || item.document.relative,
            cues: item.document.cues,
            drafts: {},
            previewVideo: item.previewVideo ?? opened.previewVideo,
          });
        } catch {
          // Skip failed batch item
        }
      }
      setSessions((prev) => [...prev, ...added]);
      setActiveId(firstSession.id);
      setActiveIndex(0);
      setFilter("all");
      setQuery("");
      const msg = added.length === 1
        ? `${added[0].name} açıldı (${added[0].cues.length} satır).`
        : `${added.length} altyazı kaynağı eklendi.`;
      setNotice(msg);
      onStatus(msg);
    } catch (err) {
      const msg = typeof err === "object" && err && "message" in err ? String(err.message) : "Kaynak açılamadı.";
      if (!msg.toLocaleLowerCase("tr-TR").includes("iptal")) {
        setNotice(`Hata: ${msg}`);
        onStatus(`Hata: ${msg}`);
      } else {
        setNotice(undefined);
        onStatus("Altyazı seçimi iptal edildi.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleLoadReference() {
    if (!current || busy) return;
    setBusy(true);
    try {
      const opened = await openSelectedSubtitle();
      const parsed = opened.document.cues;
      const refName = opened.availableFiles?.[0] || opened.document.relative;
      if (parsed.length === 0) {
        const msg = "Seçilen referans kaynağında geçerli altyazı satırı bulunamadı.";
        setNotice(msg);
        onStatus(msg);
        return;
      }
      const { drafts: aligned, refTimes, matched, merged } = matchReferenceByTimestamp(cues, parsed);
      const next: Record<number, string> = { ...drafts, ...aligned };
      commitDrafts(next);
      setLastRefById((prev) => ({
        ...prev,
        [current.id]: { name: refName, cues: parsed, offsetMs: 0 },
      }));
      setRefTimesById((prev) => ({ ...prev, [current.id]: refTimes }));
      const mergeNote = merged > 0 ? ` (${merged} satır birden çok referansı birleştirdi)` : "";
      const msg = `${matched}/${cues.length} satır zaman damgasına göre karşılaştırıldı${mergeNote} (${refName}).`;
      setNotice(msg);
      onStatus(msg);
    } catch (err) {
      const msg = typeof err === "object" && err && "message" in err ? String(err.message) : "Referans altyazı okunamadı.";
      if (!msg.toLocaleLowerCase("tr-TR").includes("iptal")) {
        setNotice(`Hata: ${msg}`);
        onStatus(`Hata: ${msg}`);
      } else {
        setNotice(undefined);
        onStatus("Referans seçimi iptal edildi.");
      }
    } finally {
      setBusy(false);
    }
  }

  function handleShiftReference(deltaMs: number) {
    if (!current) return;
    const savedRef = lastRefById[current.id];
    if (!savedRef) return;
    const nextOffset = savedRef.offsetMs + deltaMs;
    const shifted = savedRef.cues.map((c) => ({
      ...c,
      start: Math.max(0, c.start + nextOffset),
      end: Math.max(0, c.end + nextOffset),
    }));
    const { drafts: aligned, refTimes, matched, merged } = matchReferenceByTimestamp(cues, shifted);
    commitDrafts(aligned);
    setLastRefById((prev) => ({
      ...prev,
      [current.id]: { ...savedRef, offsetMs: nextOffset },
    }));
    setRefTimesById((prev) => ({ ...prev, [current.id]: refTimes }));
    const sign = nextOffset > 0 ? "+" : "";
    const mergeNote = merged > 0 ? ` (${merged} birleştirme)` : "";
    const msg = `Karşılaştırma kaydırma (${sign}${(nextOffset / 1000).toFixed(1)}s): ${matched}/${cues.length} satır eşleşti${mergeNote}.`;
    setNotice(msg);
    onStatus(msg);
  }

  const handlePushLastLineDown = useCallback((idx: number) => {
    rowActionsRef.current.pushLastLineDown(idx);
  }, []);

  const handlePushFirstLineUp = useCallback((idx: number) => {
    rowActionsRef.current.pushFirstLineUp(idx);
  }, []);

  function handleRemoveCurrent() {
    if (!current) return;
    const remaining = sessions.filter((s) => s.id !== current.id);
    setSessions(remaining);
    setActiveId(remaining[0]?.id ?? "");
    setActiveIndex(0);
    setConfirmClear(false);
    const msg = `${current.name} çeviri listesinden kaldırıldı.`;
    setNotice(msg);
    onStatus(msg);
  }

  function focusRow(index: number) {
    if (index < 0 || index >= cues.length) return;
    setActiveIndex(index);
    const pos = visibleIndices.indexOf(index);
    const container = scrollContainerRef.current;
    if (container && pos >= 0) {
      const targetTop = pos * ROW_HEIGHT_ESTIMATE;
      if (targetTop < container.scrollTop || targetTop + ROW_HEIGHT_ESTIMATE > container.scrollTop + container.clientHeight) {
        const nextScroll = Math.max(0, targetTop - Math.floor(container.clientHeight * 0.25));
        container.scrollTop = nextScroll;
        setScrollTop(nextScroll);
      }
    }
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => {
        const el = textareaRefs.current.get(index);
        if (el) {
          el.focus();
          el.scrollIntoView({ block: "nearest" });
        }
      });
    });
  }

  function jumpNextEmpty() {
    if (cues.length === 0) return;
    for (let step = 1; step <= cues.length; step += 1) {
      const idx = (activeIndex + step) % cues.length;
      if (!(drafts[idx] ?? "").trim()) {
        setFilter((f) => (f === "done" ? "all" : f));
        focusRow(idx);
        return;
      }
    }
    setNotice("Çevrilmemiş satır kalmadı.");
    onStatus("Çevrilmemiş satır kalmadı.");
  }

  function handleSwap() {
    if (!current || cues.length === 0 || translatedCount === 0) return;
    const nextCues = cues.map((c, i) => {
      const tr = drafts[i] ?? "";
      return { ...c, text: tr.trim() ? balanceTwoLines(tr) : "" };
    });
    const nextDrafts: Record<number, string> = {};
    cues.forEach((c, i) => {
      if (c.text.trim()) nextDrafts[i] = balanceTwoLines(c.text);
    });
    setSessions((list) =>
      list.map((s) => (s.id === current.id ? { ...s, cues: nextCues, drafts: nextDrafts } : s)),
    );
    setSwappedById((prev) => ({ ...prev, [current.id]: !prev[current.id] }));
    if (lastRefById[current.id]) {
      setLastRefById((prev) => ({
        ...prev,
        [current.id]: { ...prev[current.id], cues, offsetMs: 0 },
      }));
    }
    setNotice(`${translatedCount} satırda orijinal ve çeviri/referans yer değiştirildi.`);
    onStatus(`${translatedCount} satırda orijinal ve çeviri/referans yer değiştirildi.`);
  }

  function handleCopyOriginal(index: number) {
    const src = cues[index]?.text ?? "";
    if (!src) return;
    commitDrafts({ ...drafts, [index]: src });
    focusRow(index);
  }

  async function handleExportSrt() {
    if (!current || busy) return;
    const merged = cues.map((c, i) => {
      const tr = drafts[i];
      return tr !== undefined && tr.trim().length > 0 ? { ...c, text: tr } : c;
    });
    const stem = current.name.replace(/\.[^.]+$/, "");
    const outName = `${stem}.${targetLang}.${exportFormat}`;
    setBusy(true);
    try {
      const savedPath = await saveTranslatedSubtitleAs(
        merged,
        outName,
        exportFormat,
        exportFormat === "srt" ? exportEncoding : undefined,
      );
      const msg = `Çeviri kaydedildi: ${savedPath}`;
      setNotice(msg);
      onStatus(msg);
    } catch (err) {
      const msg = typeof err === "object" && err && "message" in err ? String(err.message) : "Kaydetme başarısız oldu.";
      if (msg === "Seçim iptal edildi.") {
        onStatus("Kaydetme iptal edildi.");
      } else {
        setNotice(`Hata: ${msg}`);
        onStatus(`Hata: ${msg}`);
      }
    } finally {
      setBusy(false);
    }
  }

  async function translateIndices(indices: number[], label: string) {
    if (!current || indices.length === 0) return;
    if (!translationStatus.active) {
      onOpenProviderModal();
      return;
    }
    const targetSessionId = current.id;
    const sourceCues = current.cues;
    cancelRef.current = false;
    setBusy(true);
    setNotice(undefined);
    const CHUNK = 20;
    const working: Record<number, string> = { ...drafts };
    let done = 0;
    try {
      for (let offset = 0; offset < indices.length; offset += CHUNK) {
        if (cancelRef.current) {
          setNotice(`Durduruldu · ${done} / ${indices.length} satır çevrildi.`);
          break;
        }
        const batch = indices.slice(offset, offset + CHUNK);
        setBatchProgress(`${label} · ${done}/${indices.length}`);
        const translated = await translateSubtitleCuesSession(sourceCues, batch, targetLang);
        for (const idx of batch) {
          if (translated[idx]?.text !== undefined) {
            working[idx] = translated[idx].text;
          }
        }
        done += batch.length;
        const snapshot = { ...working };
        setSessions((list) =>
          list.map((s) => (s.id === targetSessionId ? { ...s, drafts: snapshot } : s)),
        );
      }
      if (!cancelRef.current) {
        commitDrafts(working);
        const msg = `${done} satır ${LANG_LABELS[targetLang] ?? targetLang} diline çevrildi.`;
        setNotice(msg);
        onStatus(msg);
      }
    } catch (err) {
      const msg = typeof err === "object" && err && "message" in err ? String(err.message) : "Çeviri başarısız oldu.";
      setNotice(`Hata: ${msg}`);
      onStatus(`Hata: ${msg}`);
    } finally {
      setBatchProgress(undefined);
      setBusy(false);
    }
  }

  const rowActionsRef = useRef<{
    handleUndo: () => void;
    handleRedo: () => void;
    focusRow: (index: number) => void;
    moveRow: (currentIdx: number, delta: number) => void;
    translateRow: (index: number) => void;
    pushLastLineDown: (index: number) => void;
    pushFirstLineUp: (index: number) => void;
  }>({
    handleUndo: () => {},
    handleRedo: () => {},
    focusRow: () => {},
    moveRow: () => {},
    translateRow: () => {},
    pushLastLineDown: () => {},
    pushFirstLineUp: () => {},
  });
  rowActionsRef.current = {
    handleUndo,
    handleRedo,
    focusRow,
    moveRow: (currentIdx: number, delta: number) => {
      const pos = visibleIndices.indexOf(currentIdx);
      if (pos >= 0) {
        const nextIdx = visibleIndices[pos + delta];
        if (nextIdx !== undefined) focusRow(nextIdx);
        return;
      }
      focusRow(currentIdx + delta);
    },
    translateRow: (rowIdx: number) => {
      setActiveIndex(rowIdx);
      void translateIndices([rowIdx], `${rowIdx + 1}. satır`);
    },
    pushLastLineDown: (rowIdx: number) => {
      if (rowIdx + 1 >= cues.length) return;
      const raw = (drafts[rowIdx] ?? "").trim();
      if (!raw) return;
      const lines = raw.split("\n");
      const moved = lines.pop()!.trim();
      const kept = lines.join("\n").trim();
      const next: Record<number, string> = { ...drafts };
      if (kept) next[rowIdx] = kept;
      else delete next[rowIdx];
      const existingNext = (next[rowIdx + 1] ?? "").trim();
      next[rowIdx + 1] = existingNext ? `${moved}\n${existingNext}` : moved;
      commitDrafts(next);
      onStatus(`${rowIdx + 1}. satırın son dizesi ${rowIdx + 2}. satıra taşındı.`);
    },
    pushFirstLineUp: (rowIdx: number) => {
      if (rowIdx <= 0) return;
      const raw = (drafts[rowIdx] ?? "").trim();
      if (!raw) return;
      const lines = raw.split("\n");
      const moved = lines.shift()!.trim();
      const kept = lines.join("\n").trim();
      const next: Record<number, string> = { ...drafts };
      if (kept) next[rowIdx] = kept;
      else delete next[rowIdx];
      const existingPrev = (next[rowIdx - 1] ?? "").trim();
      next[rowIdx - 1] = existingPrev ? `${existingPrev}\n${moved}` : moved;
      commitDrafts(next);
      onStatus(`${rowIdx + 1}. satırın ilk dizesi ${rowIdx}. satıra taşındı.`);
    },
  };

  const handleKeyDown = useCallback((e: KeyboardEvent<HTMLTextAreaElement>, idx: number) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      rowActionsRef.current.handleUndo();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
      e.preventDefault();
      rowActionsRef.current.handleRedo();
      return;
    }
    if (e.key === "ArrowDown") {
      const el = e.currentTarget;
      const atLastLine = el.selectionStart === el.selectionEnd && !el.value.slice(el.selectionEnd).includes("\n");
      if (e.ctrlKey || e.metaKey || atLastLine) {
        e.preventDefault();
        rowActionsRef.current.moveRow(idx, 1);
      }
      return;
    }
    if (e.key === "ArrowUp") {
      const el = e.currentTarget;
      const atFirstLine = el.selectionStart === el.selectionEnd && !el.value.slice(0, el.selectionStart).includes("\n");
      if (e.ctrlKey || e.metaKey || atFirstLine) {
        e.preventDefault();
        rowActionsRef.current.moveRow(idx, -1);
      }
      return;
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      rowActionsRef.current.moveRow(idx, 1);
    }
  }, []);

  const handleTranslateRow = useCallback((rowIdx: number) => {
    rowActionsRef.current.translateRow(rowIdx);
  }, []);

  return (
    <div
      className="studio-translator-wrap"
      aria-label="Yan yana çeviri modu"
      style={{
        margin: 0,
        maxHeight: "none",
        flex: "1 1 auto",
        minHeight: 0,
        display: "flex",
        flexDirection: "column",
        gap: 8,
        padding: 0,
        overflow: "hidden",
        boxSizing: "border-box",
      }}
    >
      <input
        ref={openInputRef}
        type="file"
        accept=".srt,.ass,.ssa,.vtt,.sub,.sbv,.lrc,.ttml,.txt"
        multiple
        hidden
        onChange={(e) => {
          void handleAddFiles(e.target.files);
          e.target.value = "";
        }}
      />
      <input
        ref={refInputRef}
        type="file"
        accept=".srt,.ass,.ssa,.vtt,.sub,.sbv,.lrc,.ttml,.txt"
        hidden
        onChange={(e) => {
          e.target.value = "";
        }}
      />

      {/* Top toolbar: exact same .studio-header-left card as Düzenleme / Senkron / Eşleştirme */}
      <div className="studio-header-left translator-toolbar">
        <button
          type="button"
          className="release-primary"
          disabled={busy}
          title="SRT/SUB, video (MKV/MP4), klasör, ZIP veya RAR kaynağı aç"
          onClick={() => void handleOpenNativeSource()}
          style={{ height: 32, padding: "0 11px", display: "inline-flex", alignItems: "center", gap: 5, fontSize: "calc(12.5px * var(--font-scale))", flexShrink: 0 }}
        >
          <FilePlus2 size={14} aria-hidden="true" /> Altyazı seç
        </button>
        {current && (
          <>
            {translationStatus.active && translationStatus.provider ? (
              <button
                type="button"
                disabled={busy}
                onClick={onOpenProviderModal}
                aria-label={`${PROVIDER_LABELS[translationStatus.provider]} bağlı — değiştir`}
                title={`${PROVIDER_LABELS[translationStatus.provider]} · Bağlı (değiştirmek için tıklayın)`}
                style={{
                  position: "relative",
                  height: 30,
                  minWidth: 92,
                  padding: "0 10px",
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 5,
                  fontSize: "calc(11.2px * var(--font-scale))",
                  fontWeight: 600,
                  whiteSpace: "nowrap",
                  flexShrink: 0,
                }}
              >
                {translationStatus.provider === "gemini" && (
                  <>
                    <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
                      <defs>
                        <linearGradient id="gemini-star-grad" x1="0" y1="0" x2="1" y2="1">
                          <stop offset="0%" stopColor="#4285F4" />
                          <stop offset="55%" stopColor="#8B5CF6" />
                          <stop offset="100%" stopColor="#EC4899" />
                        </linearGradient>
                      </defs>
                      <path d="M12 2c.6 5.2 4.8 9.4 10 10-5.2.6-9.4 4.8-10 10-.6-5.2-4.8-9.4-10-10 5.2-.6 9.4-4.8 10-10z" fill="url(#gemini-star-grad)" />
                    </svg>
                    <span>Gemini</span>
                  </>
                )}
                {translationStatus.provider === "microsoft_translator" && (
                  <>
                    <svg width="13" height="13" viewBox="0 0 20 20" aria-hidden="true">
                      <rect x="1" y="1" width="8.5" height="8.5" rx="1" fill="#F25022" />
                      <rect x="10.5" y="1" width="8.5" height="8.5" rx="1" fill="#7FBA00" />
                      <rect x="1" y="10.5" width="8.5" height="8.5" rx="1" fill="#00A4EF" />
                      <rect x="10.5" y="10.5" width="8.5" height="8.5" rx="1" fill="#FFB900" />
                    </svg>
                    <span>Microsoft</span>
                  </>
                )}
                {translationStatus.provider === "deepl" && (
                  <>
                    <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
                      <path d="M12 2.5L21 7.7v8.6L12 21.5 3 16.3V7.7L12 2.5z" fill="#0F2B46" />
                      <path d="M8.5 8h4.2c2.2 0 3.6 1.4 3.6 4s-1.4 4-3.6 4H8.5V8zm2.1 1.8v4.4h1.9c1.1 0 1.7-.7 1.7-2.2s-.6-2.2-1.7-2.2h-1.9z" fill="#FFFFFF" />
                    </svg>
                    <span>DeepL</span>
                  </>
                )}
                <span
                  aria-hidden="true"
                  style={{
                    width: 6,
                    height: 6,
                    borderRadius: "50%",
                    background: "#10b981",
                    flexShrink: 0,
                  }}
                />
              </button>
            ) : (
              <button
                type="button"
                disabled={busy}
                title="Çeviri sağlayıcısı seç ve API anahtarıyla bağlan (Gemini, Microsoft, DeepL)"
                onClick={onOpenProviderModal}
                style={{
                  height: 30,
                  minWidth: 92,
                  padding: "0 10px",
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 5,
                  fontSize: "calc(11.2px * var(--font-scale))",
                  fontWeight: 600,
                  whiteSpace: "nowrap",
                  flexShrink: 0,
                }}
              >
                <Plug size={12} aria-hidden="true" />
                <span>Bağla</span>
              </button>
            )}
            <select
              aria-label="Çeviri modu hedef dili"
              title="Çevirinin yapılacağı hedef dili seçin"
              value={targetLang}
              disabled={busy}
              onChange={(e) => setTargetLang(e.target.value)}
              style={{ height: 30, padding: "1px 4px", fontSize: "calc(11.2px * var(--font-scale))", flex: "0 0 auto", width: 86, minWidth: 74 }}
            >
              {Object.entries(LANG_LABELS).map(([code, label]) => (
                <option key={code} value={code}>{label}</option>
              ))}
            </select>
            {busy ? (
              <button
                type="button"
                title="Devam eden toplu çeviri işlemini durdur"
                onClick={() => { cancelRef.current = true; }}
                style={{ height: 30, padding: "0 8px", fontSize: "calc(11.2px * var(--font-scale))", whiteSpace: "nowrap", flex: "0 1 116px", minWidth: 0, justifyContent: "center" }}
              >
                <Square size={12} aria-hidden="true" /> Durdur ({batchProgress})
              </button>
            ) : (
              <button
                type="button"
                disabled={emptyCount === 0}
                title={`Çevrilmemiş tüm satırları sırayla çevirir (${emptyCount} boş)`}
                onClick={() => {
                  const missing = cues.map((_, i) => i).filter((i) => !(drafts[i] ?? "").trim());
                  void translateIndices(missing, "Tüm satırlar");
                }}
                style={{ height: 30, padding: "0 8px", fontSize: "calc(11.2px * var(--font-scale))", whiteSpace: "nowrap", flex: "0 1 116px", minWidth: 0, display: "inline-flex", alignItems: "center", gap: 4, justifyContent: "center" }}
              >
                <Languages size={12} aria-hidden="true" />
                <span>Tümünü çevir</span>
              </button>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={jumpNextEmpty}
              aria-label="Sıradaki boş satır"
              title="Sıradaki boş satıra atla"
              style={{ height: 30, padding: "0 8px", fontSize: "calc(11.2px * var(--font-scale))", whiteSpace: "nowrap", flex: "0 1 108px", minWidth: 0, justifyContent: "center" }}
            >
              <SkipForward size={12} aria-hidden="true" /> <span className="translator-btn-label">Sıradaki</span>
            </button>
            <button
              type="button"
              disabled={busy || !cues[activeIndex]}
              onClick={() => handleCopyOriginal(activeIndex)}
              aria-label="Orijinalden kopyala"
              title="Orijinal metni çeviri kutusuna kopyala"
              style={{ height: 30, padding: "0 8px", fontSize: "calc(11.2px * var(--font-scale))", whiteSpace: "nowrap", flex: "0 1 108px", minWidth: 0, justifyContent: "center" }}
            >
              <Copy size={12} aria-hidden="true" /> <span className="translator-btn-label">Kopyala</span>
            </button>
            <button
              type="button"
              disabled={busy || translatedCount === 0}
              onClick={handleSwap}
              aria-label="Orijinal ve çeviriyi yer değiştir"
              title="Orijinal ve çeviri metinlerini yer değiştir (Takas)"
              style={{ height: 30, padding: "0 8px", fontSize: "calc(11.2px * var(--font-scale))", whiteSpace: "nowrap", flex: "0 1 104px", minWidth: 0, justifyContent: "center" }}
            >
              <ArrowLeftRight size={12} aria-hidden="true" /> <span className="translator-btn-label">Takas</span>
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleLoadReference()}
              aria-label="Karşılaştırmak için altyazı yükle"
              title="Sağ sütuna karşılaştırmak veya birleştirmek için ikinci bir altyazı yükle (SRT, ASS, SSA, VTT, SUB, MKV/MP4, ZIP, RAR)"
              style={{ height: 30, padding: "0 8px", fontSize: "calc(11.2px * var(--font-scale))", whiteSpace: "nowrap", flex: "0 1 108px", minWidth: 0, justifyContent: "center" }}
            >
              <FileText size={12} aria-hidden="true" /> <span className="translator-btn-label">Karşılaştır</span>
            </button>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 3, flexShrink: 0 }}>
              <button
                type="button"
                disabled={busy || undoStack.length === 0}
                onClick={handleUndo}
                title="Geri al (Ctrl+Z)"
                aria-label="Geri al"
                style={{ height: 30, width: 28, minWidth: 28, padding: 0, display: "inline-flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}
              >
                <RotateCcw size={13} aria-hidden="true" />
              </button>
              <button
                type="button"
                disabled={busy || redoStack.length === 0}
                onClick={handleRedo}
                title="Yinele (Ctrl+Y)"
                aria-label="Yinele"
                style={{ height: 30, width: 28, minWidth: 28, padding: 0, display: "inline-flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}
              >
                <RotateCw size={13} aria-hidden="true" />
              </button>
            </span>
          </>
        )}
      </div>

      {!current ? (
        <div style={{ display: "grid", gap: 8, flex: "1 1 auto", alignContent: "start" }}>
          {active && (
            <NativeDrop
              hint="Çevirmek için SRT/SUB, video (MKV/MP4), klasör, ZIP veya RAR bırakın."
              disabled={busy}
              onChoose={(drop) => void handleOpenNativeSource(drop.id)}
            />
          )}
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: 8,
              padding: 28,
              border: "1px dashed var(--border-subtle)",
              borderRadius: 8,
            }}
          >
            <Languages size={26} aria-hidden="true" style={{ color: "var(--accent-teal, #0f766e)" }} />
            <strong style={{ fontSize: "calc(13.5px * var(--font-scale))" }}>Bağımsız Yan Yana Çeviri Modu</strong>
            <p className="operation-hint" style={{ margin: 0, textAlign: "center", maxWidth: 480 }}>
              Diğer sekmelerden bağımsız çalışır. Sol üstteki <strong>Altyazı seç</strong> ile veya sürükle-bırakla <strong>SRT, MKV/MP4, klasör, ZIP veya RAR</strong> açabilirsiniz.
            </p>
          </div>
        </div>
      ) : (
        <>
          {active && (
            <NativeDrop
              hint="Üstüne yeni altyazı, MKV/MP4, klasör, ZIP veya RAR eklemek için bırakın."
              disabled={busy}
              hidden
              onChoose={(drop) => void handleOpenNativeSource(drop.id)}
            />
          )}
          {/* Filter, search & multi-file switcher */}
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6, flexShrink: 0 }}>
            <div role="group" aria-label="Çeviri satır filtresi" style={{ display: "inline-flex", alignItems: "center", gap: 4, margin: 0 }}>
              {([
                ["all", `Tümü (${cues.length})`],
                ["empty", `Boş (${emptyCount})`],
                ["done", `Çevrilen (${translatedCount})`],
              ] as const).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={filter === key}
                  title={
                    key === "all"
                      ? "Tüm satırları göster"
                      : key === "empty"
                        ? "Yalnızca henüz çevrilmemiş satırları göster"
                        : "Yalnızca çevrilmiş satırları göster"
                  }
                  onClick={() => setFilter(key)}
                  style={{ height: 26, minHeight: 26, padding: "0 8px", display: "inline-flex", alignItems: "center", fontSize: "calc(11.5px * var(--font-scale))" }}
                >
                  {label}
                </button>
              ))}
            </div>
            <input
              type="text"
              aria-label="Çeviri tablosunda ara"
              placeholder="Ara…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              style={{ flex: "0 1 160px", minWidth: 100, height: 26, padding: "2px 8px", fontSize: "calc(11.5px * var(--font-scale))", boxSizing: "border-box" }}
            />
            <select
              aria-label="Çeviri dosyası seç"
              value={current.id}
              disabled={busy}
              onChange={(e) => {
                const nextId = e.target.value;
                setActiveId(nextId);
                setActiveIndex(0);
                const nextSession = sessions.find((s) => s.id === nextId);
                if (nextSession?.previewVideo) {
                  setPreviewVideo(nextSession.previewVideo);
                } else {
                  setPreviewVideo(undefined);
                }
              }}
              style={{ flex: "1 1 220px", minWidth: 160, height: 26, padding: "1px 6px", fontSize: "calc(11.5px * var(--font-scale))", boxSizing: "border-box" }}
            >
              {sessions.map((s, i) => {
                const done = Object.values(s.drafts).filter((v) => v.trim()).length;
                return (
                  <option key={s.id} value={s.id}>
                    {sessions.length > 1 ? `${i + 1}/${sessions.length} · ` : ""}{s.name}{done > 0 ? ` (${done})` : ""}
                  </option>
                );
              })}
            </select>
            {lastRefById[current.id] && (
              <span
                title="Referans altyazıyı zaman ekseninde kaydırıp yeniden eşleştir"
                style={{ display: "inline-flex", alignItems: "center", gap: 3, flexShrink: 0 }}
              >
                <button
                  type="button"
                  disabled={busy}
                  title="Referansı 0.5 saniye geri kaydır"
                  onClick={() => handleShiftReference(-500)}
                  style={{ height: 24, minWidth: 24, padding: "0 5px", fontSize: "calc(11px * var(--font-scale))" }}
                >
                  −
                </button>
                <span style={{ fontSize: "calc(11px * var(--font-scale))", color: "var(--text-muted)", minWidth: 46, textAlign: "center" }}>
                  K. {lastRefById[current.id].offsetMs > 0 ? "+" : ""}
                  {(lastRefById[current.id].offsetMs / 1000).toFixed(1)}s
                </span>
                <button
                  type="button"
                  disabled={busy}
                  title="Referansı 0.5 saniye ileri kaydır"
                  onClick={() => handleShiftReference(500)}
                  style={{ height: 24, minWidth: 24, padding: "0 5px", fontSize: "calc(11px * var(--font-scale))" }}
                >
                  +
                </button>
              </span>
            )}
            {!showCps && (
              <button
                type="button"
                title="K/s (karakter/saniye) sütununu tekrar göster"
                onClick={toggleCpsColumn}
                style={{ height: 26, minHeight: 26, padding: "0 7px", fontSize: "calc(11px * var(--font-scale))", flexShrink: 0 }}
              >
                + K/s
              </button>
            )}
            <button
              type="button"
              aria-pressed={showVideo}
              title="İsteğe bağlı canlı video önizlemesini aç veya kapat"
              onClick={() => {
                if (!showVideo) {
                  const sessionVideo = sessions.find((s) => s.id === activeId)?.previewVideo ?? previewVideo;
                  if (sessionVideo) {
                    setPreviewVideo(sessionVideo);
                    setShowVideo(true);
                  } else {
                    void handlePickTranslatorVideo();
                  }
                } else {
                  setShowVideo(false);
                }
              }}
              style={{ height: 26, minHeight: 26, padding: "0 7px", display: "inline-flex", alignItems: "center", gap: 4, fontSize: "calc(11px * var(--font-scale))", flexShrink: 0 }}
            >
              <Film size={12} aria-hidden="true" />
              <span>Video</span>
            </button>
            <span style={{ fontSize: "calc(11.5px * var(--font-scale))", color: "var(--text-muted)", whiteSpace: "nowrap" }}>
              <strong>{translatedCount}/{cues.length}</strong> (%{pct})
            </span>
          </div>

          {showVideo && active && (
            <div className="translator-video-wrap">
              <SubtitleVideoPlayer
                video={previewVideo}
                cues={previewCues}
                selectedIndex={activeIndex}
                previewSize="Normal"
                previewContrast={true}
                busy={busy}
                active={active && showVideo}
                overlayVisible={active && showVideo && !overlaySuppressed}
                compactControls
                seekRequest={videoSeekRequest}
                onPickVideo={() => void handlePickTranslatorVideo()}
                onCloseVideo={() => {
                  setShowVideo(false);
                }}
                onSelectCueIndex={(idx) => {
                  setActiveIndex(idx);
                  const pos = visibleIndices.indexOf(idx);
                  const container = scrollContainerRef.current;
                  if (container && pos >= 0) {
                    const targetTop = pos * ROW_HEIGHT_ESTIMATE;
                    if (
                      targetTop < container.scrollTop ||
                      targetTop + ROW_HEIGHT_ESTIMATE > container.scrollTop + container.clientHeight
                    ) {
                      const nextScroll = Math.max(0, targetTop - Math.floor(container.clientHeight * 0.25));
                      container.scrollTop = nextScroll;
                      setScrollTop(nextScroll);
                    }
                  }
                }}
              />
            </div>
          )}

          {notice && (
            <FeedbackNotice
              as="div"
              role="status"
              tone={notice.startsWith("Hata:") ? "error" : undefined}
              dismissLabel="Çeviri bildirimini kapat"
              onDismiss={() => setNotice(undefined)}
            >
              {notice}
            </FeedbackNotice>
          )}

          {/* Side-by-side table (virtualized for smooth 60fps on large subtitles) */}
          <div
            ref={scrollContainerRef}
            tabIndex={0}
            onScroll={handleTableScroll}
            onKeyDown={(e) => {
              const target = e.target as HTMLElement | null;
              if (target && (target.tagName === "TEXTAREA" || target.tagName === "INPUT" || target.tagName === "SELECT")) {
                return;
              }
              if (e.key === "ArrowDown") {
                e.preventDefault();
                rowActionsRef.current.moveRow(activeIndex, 1);
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                rowActionsRef.current.moveRow(activeIndex, -1);
              } else if (e.key === "Enter") {
                e.preventDefault();
                focusRow(activeIndex);
              }
            }}
            style={{ flex: "1 1 auto", minHeight: 0, minWidth: 0, overflowY: "auto", overflowX: "hidden", border: "1px solid var(--border-subtle)", borderRadius: 7, outline: "none" }}
          >
            <table style={{ width: "100%", maxWidth: "100%", borderCollapse: "collapse", tableLayout: "fixed" }}>
              <thead style={{ position: "sticky", top: 0, zIndex: 2, background: "var(--bg-card-alt)" }}>
                <tr>
                  <th style={{ width: 28, padding: "5px 3px", textAlign: "left" }}>#</th>
                  <th style={{ width: lastRefById[current.id] ? 74 : 82, padding: "5px 2px", textAlign: "left" }}>Zaman</th>
                  {showCps && (
                    <th
                      className="translator-cps-th"
                      style={{ width: 50, padding: "5px 2px", textAlign: "center", position: "relative" }}
                    >
                      <button
                        type="button"
                        className="translator-cps-close"
                        aria-label="K/s sütununu gizle"
                        title="K/s sütununu gizle"
                        onClick={toggleCpsColumn}
                        style={{
                          position: "absolute",
                          left: 0,
                          top: "50%",
                          transform: "translateY(-50%)",
                          width: 14,
                          height: 14,
                          padding: 0,
                          border: 0,
                          background: "transparent",
                          color: "var(--text-muted)",
                          fontSize: 12,
                          fontWeight: 700,
                          lineHeight: 1,
                          display: "inline-flex",
                          alignItems: "center",
                          justifyContent: "center",
                          cursor: "pointer",
                        }}
                      >
                        ×
                      </button>
                      <span>K/s</span>
                    </th>
                  )}
                  <th style={{ width: lastRefById[current.id] ? "25%" : undefined, padding: "5px 6px", textAlign: "left" }}>
                    {swappedById[current.id] ? "Karşılaştırılan Metin" : "Orijinal Metin"}
                  </th>
                  {Boolean(lastRefById[current.id]) && (
                    <th style={{ width: 74, padding: "5px 2px", textAlign: "right" }}>
                      K. Zaman
                    </th>
                  )}
                  <th style={{ padding: "5px 6px", textAlign: "left" }}>
                    {swappedById[current.id]
                      ? `Orijinal / Çeviri (${LANG_LABELS[targetLang] ?? targetLang})`
                      : lastRefById[current.id]
                        ? `Karşılaştır / Çeviri (${LANG_LABELS[targetLang] ?? targetLang})`
                        : `Çeviri (${LANG_LABELS[targetLang] ?? targetLang})`}
                  </th>
                  <th style={{ width: 90, padding: "5px 4px", textAlign: "center" }}>İşlem</th>
                </tr>
              </thead>
              <tbody>
                {active && topSpacerHeight > 0 && (
                  <tr aria-hidden="true">
                    <td colSpan={tableColSpan} style={{ height: topSpacerHeight, padding: 0, border: 0 }} />
                  </tr>
                )}
                {windowedIndices.map((idx) => (
                  <TranslatorRow
                    key={idx}
                    idx={idx}
                    cue={cues[idx]}
                    refTime={refTimesById[current.id]?.[idx]}
                    hasRef={Boolean(lastRefById[current.id])}
                    showCps={showCps}
                    trVal={drafts[idx] ?? ""}
                    isSelected={activeIndex === idx}
                    busy={busy}
                    registerTextarea={registerTextarea}
                    onSelect={handleSelectRow}
                    onKeyDown={handleKeyDown}
                    onChangeDraft={handleChangeDraft}
                    onTranslateRow={handleTranslateRow}
                    onPushLastLineDown={handlePushLastLineDown}
                    onPushFirstLineUp={handlePushFirstLineUp}
                    canPushDown={idx + 1 < cues.length}
                    canPushUp={idx > 0}
                  />
                ))}
                {active && bottomSpacerHeight > 0 && (
                  <tr aria-hidden="true">
                    <td colSpan={tableColSpan} style={{ height: bottomSpacerHeight, padding: 0, border: 0 }} />
                  </tr>
                )}
                {visibleIndices.length === 0 && (
                  <tr>
                    <td colSpan={tableColSpan} style={{ padding: 18, textAlign: "center", color: "var(--text-muted)" }}>
                      Filtreye uyan satır yok.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          {/* Footer */}
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 6, flexShrink: 0, paddingTop: 2 }}>
            <div className="action-row" style={{ gap: 6 }}>
              {confirmClear ? (
                <>
                  <span style={{ fontSize: "calc(11.5px * var(--font-scale))", color: "var(--text-muted)" }}>Tüm çeviriler temizlensin mi?</span>
                  <button type="button" disabled={busy} onClick={() => { commitDrafts({}); setConfirmClear(false); }}>Evet</button>
                  <button type="button" disabled={busy} onClick={() => setConfirmClear(false)}>Vazgeç</button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    disabled={busy || !(drafts[activeIndex] ?? "").length}
                    title={`Seçili satırın (${activeIndex + 1}. satır) çevirisini temizle`}
                    onClick={() => {
                      if (!current || !(drafts[activeIndex] ?? "").length) return;
                      const next = { ...drafts };
                      delete next[activeIndex];
                      commitDrafts(next);
                      const msg = `${activeIndex + 1}. satırın çevirisi temizlendi.`;
                      setNotice(msg);
                      onStatus(msg);
                    }}
                  >
                    Satırı temizle
                  </button>
                  <button type="button" disabled={busy || translatedCount === 0} title="Bu dosyadaki tüm çeviri metinlerini temizle" onClick={() => setConfirmClear(true)}>
                    Çevirileri temizle
                  </button>
                  <button type="button" disabled={busy} title="Açık altyazı dosyasını çeviri listesinden kaldır" onClick={handleRemoveCurrent}>
                    Kaldır
                  </button>
                </>
              )}
            </div>
            <div className="action-row" style={{ gap: 6, alignItems: "center" }}>
              <select
                aria-label="Çeviri kayıt biçimi"
                title="Kaydedilecek altyazı dosya biçimini seçin"
                value={exportFormat}
                disabled={busy || translatedCount === 0}
                onChange={(e) => setExportFormat(e.target.value as SubtitleExportFormat)}
                style={{ height: 30, padding: "2px 6px", fontSize: "calc(11.5px * var(--font-scale))" }}
              >
                {(Object.entries(EXPORT_FORMAT_LABELS) as [SubtitleExportFormat, string][]).map(([fmt, label]) => (
                  <option key={fmt} value={fmt}>{label}</option>
                ))}
              </select>
              {exportFormat === "srt" && (
                <select
                  aria-label="Çeviri kayıt kodlaması"
                  title="SRT dosyası için karakter kodlamasını seçin"
                  value={exportEncoding}
                  disabled={busy || translatedCount === 0}
                  onChange={(e) => setExportEncoding(e.target.value as SubtitleOutputEncoding)}
                  style={{ height: 30, padding: "2px 6px", fontSize: "calc(11.5px * var(--font-scale))" }}
                >
                  {(Object.entries(EXPORT_ENCODING_LABELS) as [SubtitleOutputEncoding, string][]).map(([enc, label]) => (
                    <option key={enc} value={enc}>{label}</option>
                  ))}
                </select>
              )}
              <button
                type="button"
                className="release-primary"
                disabled={busy || translatedCount === 0}
                title="Formatı ve kayıt klasörünü seçerek çeviriyi kaydet"
                onClick={() => void handleExportSrt()}
              >
                <Save size={13} aria-hidden="true" /> Çeviriyi Farklı Kaydet
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export default memo(SubtitleTranslatorMode);
