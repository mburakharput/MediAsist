import { useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ArrowLeftRight, Copy, FilePlus2, FileText, Languages, RotateCcw, RotateCw, Save, SkipForward, Square } from "lucide-react";
import {
  openDroppedSubtitle,
  openSelectedSubtitle,
  switchSelectedSubtitleBatchItem,
  translateSubtitleCuesSession,
  type SubtitleCue,
  type TranslationProviderId,
  type TranslationSessionStatusDto,
} from "./services/native";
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
}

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

function serializeSrt(cues: SubtitleCue[]): string {
  return cues
    .map((cue, idx) => `${idx + 1}\n${formatMs(cue.start)} --> ${formatMs(cue.end)}\n${cue.text}`)
    .join("\n\n") + "\n";
}

function calcCps(text: string, startMs: number, endMs: number): number {
  const durMs = endMs - startMs;
  if (durMs <= 0) return 0;
  const plain = text.replace(/<[^>]+>/g, "").replace(/\{[^}]+\}/g, "").replace(/\s+/g, " ").trim();
  if (!plain) return 0;
  return plain.length / (durMs / 1000);
}

interface Props {
  active?: boolean;
  translationStatus: TranslationSessionStatusDto;
  onOpenProviderModal: () => void;
  onStatus: (msg: string) => void;
}

export default function SubtitleTranslatorMode({
  active = false,
  translationStatus,
  onOpenProviderModal,
  onStatus,
}: Props) {
  const [sessions, setSessions] = useState<TranslatorSession[]>([]);
  const [activeId, setActiveId] = useState<string>("");
  const [targetLang, setTargetLang] = useState("tr");
  const [undoById, setUndoById] = useState<Record<string, Array<Record<number, string>>>>({});
  const [redoById, setRedoById] = useState<Record<string, Array<Record<number, string>>>>({});
  const [activeIndex, setActiveIndex] = useState(0);
  const [filter, setFilter] = useState<"all" | "empty" | "done">("all");
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [batchProgress, setBatchProgress] = useState<string>();
  const [confirmClear, setConfirmClear] = useState(false);
  const [notice, setNotice] = useState<string>();
  const cancelRef = useRef(false);
  const openInputRef = useRef<HTMLInputElement | null>(null);
  const refInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRefs = useRef<Map<number, HTMLTextAreaElement>>(new Map());

  const current = useMemo(
    () => sessions.find((s) => s.id === activeId) ?? sessions[0],
    [sessions, activeId],
  );
  const cues = current?.cues ?? [];
  const drafts = current?.drafts ?? {};
  const undoStack = current ? (undoById[current.id] ?? []) : [];
  const redoStack = current ? (redoById[current.id] ?? []) : [];

  const translatedCount = useMemo(
    () => cues.reduce((acc, _, i) => acc + ((drafts[i] ?? "").trim() ? 1 : 0), 0),
    [cues, drafts],
  );
  const emptyCount = cues.length - translatedCount;
  const pct = cues.length > 0 ? Math.round((translatedCount / cues.length) * 100) : 0;

  const visibleIndices = useMemo(() => {
    const q = query.trim().toLowerCase();
    const out: number[] = [];
    for (let i = 0; i < cues.length; i += 1) {
      const tr = (drafts[i] ?? "").trim();
      if (filter === "empty" && tr) continue;
      if (filter === "done" && !tr) continue;
      if (q) {
        const hay = `${cues[i].text}\n${drafts[i] ?? ""}`.toLowerCase();
        if (!hay.includes(q)) continue;
      }
      out.push(i);
    }
    return out;
  }, [cues, drafts, filter, query]);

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
    if (added.length === 0) {
      setNotice("Seçilen SRT dosyalarında geçerli altyazı satırı bulunamadı.");
      return;
    }
    setSessions((prev) => [...prev, ...added]);
    setActiveId(added[0].id);
    setActiveIndex(0);
    setFilter("all");
    setQuery("");
    setNotice(
      added.length === 1
        ? `${added[0].name} açıldı (${added[0].cues.length} satır).`
        : `${added.length} altyazı dosyası eklendi.`,
    );
  }

  async function handleOpenNativeSource(dropId?: number) {
    setBusy(true);
    setNotice(dropId !== undefined ? "Bırakılan kaynak (SRT / MKV / Klasör / ZIP / RAR) açılıyor…" : "Altyazı kaynağı açılıyor…");
    try {
      const opened = dropId !== undefined
        ? await openDroppedSubtitle(dropId)
        : await openSelectedSubtitle();
      const added: TranslatorSession[] = [];
      const firstSession: TranslatorSession = {
        id: `${Date.now()}-0-${Math.random().toString(36).slice(2, 7)}`,
        name: opened.document.relative,
        cues: opened.document.cues,
        drafts: {},
      };
      added.push(firstSession);
      const batch = opened.availableFiles ?? [];
      for (let i = 1; i < batch.length; i += 1) {
        try {
          const item = await switchSelectedSubtitleBatchItem(i);
          added.push({
            id: `${Date.now()}-${i}-${Math.random().toString(36).slice(2, 7)}`,
            name: item.document.relative,
            cues: item.document.cues,
            drafts: {},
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
      setNotice(
        added.length === 1
          ? `${added[0].name} açıldı (${added[0].cues.length} satır).`
          : `${added.length} altyazı kaynağı eklendi.`,
      );
    } catch (err) {
      const msg = typeof err === "object" && err && "message" in err ? String(err.message) : "Kaynak açılamadı.";
      if (msg !== "Seçim iptal edildi.") setNotice(`Hata: ${msg}`);
    } finally {
      setBusy(false);
    }
  }

  function handleRemoveCurrent() {
    if (!current) return;
    const remaining = sessions.filter((s) => s.id !== current.id);
    setSessions(remaining);
    setActiveId(remaining[0]?.id ?? "");
    setActiveIndex(0);
    setConfirmClear(false);
    setNotice(`${current.name} çeviri listesinden kaldırıldı.`);
  }

  function focusRow(index: number) {
    if (index < 0 || index >= cues.length) return;
    setActiveIndex(index);
    window.requestAnimationFrame(() => {
      const el = textareaRefs.current.get(index);
      if (el) {
        el.focus();
        el.scrollIntoView({ block: "nearest" });
      }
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
  }

  function handleSwap() {
    if (!current || cues.length === 0 || translatedCount === 0) return;
    const nextCues = cues.map((c, i) => {
      const tr = drafts[i];
      return tr !== undefined && tr.trim() ? { ...c, text: tr } : c;
    });
    const nextDrafts: Record<number, string> = {};
    cues.forEach((c, i) => {
      if ((drafts[i] ?? "").trim()) nextDrafts[i] = c.text;
    });
    setSessions((list) =>
      list.map((s) => (s.id === current.id ? { ...s, cues: nextCues, drafts: nextDrafts } : s)),
    );
    setNotice(`${translatedCount} satırda orijinal ve çeviri yer değiştirildi.`);
  }

  function handleCopyOriginal(index: number) {
    const src = cues[index]?.text ?? "";
    if (!src) return;
    commitDrafts({ ...drafts, [index]: src });
    focusRow(index);
  }

  function handleExportSrt() {
    if (!current) return;
    const merged = cues.map((c, i) => {
      const tr = drafts[i];
      return tr !== undefined && tr.trim().length > 0 ? { ...c, text: tr } : c;
    });
    const content = serializeSrt(merged);
    const stem = current.name.replace(/\.[^.]+$/, "");
    const outName = `${stem}.${targetLang}.srt`;
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = outName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    const msg = `Çeviri dışa aktarıldı: ${outName}`;
    setNotice(msg);
    onStatus(msg);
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

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>, idx: number) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      handleUndo();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
      e.preventDefault();
      handleRedo();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key === "ArrowDown") {
      e.preventDefault();
      focusRow(idx + 1);
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key === "ArrowUp") {
      e.preventDefault();
      focusRow(idx - 1);
      return;
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      focusRow(idx + 1);
    }
  }

  return (
    <section
      className="release-data-panel studio-subpanel"
      aria-label="Yan yana çeviri modu"
      style={{
        margin: 0,
        maxHeight: "none",
        flex: "1 1 auto",
        minHeight: 0,
        display: "flex",
        flexDirection: "column",
        gap: 6,
        padding: "5px 8px 8px",
        overflow: "hidden",
        boxSizing: "border-box",
      }}
    >
      <input
        ref={openInputRef}
        type="file"
        accept=".srt"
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
        accept=".srt"
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file || !current) return;
          void file.text().then((content) => {
            const parsed = parseSrtCues(content);
            if (parsed.length === 0) {
              setNotice("Referans SRT dosyasında geçerli satır bulunamadı.");
              return;
            }
            const next: Record<number, string> = { ...drafts };
            const count = Math.min(cues.length, parsed.length);
            for (let i = 0; i < count; i += 1) next[i] = parsed[i].text;
            commitDrafts(next);
            setNotice(`${count} satır referans altyazıdan yüklendi (${file.name}).`);
          }).catch(() => setNotice("Referans altyazı dosyası okunamadı."));
        }}
      />

      {/* Top toolbar: starts with Altyazı seç in the top-left corner, matches Düzenleme button sizing */}
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 5, flexShrink: 0 }}>
        <button
          type="button"
          className="release-primary"
          disabled={busy}
          onClick={() => void handleOpenNativeSource()}
          style={{ height: 30, padding: "0 10px", display: "inline-flex", alignItems: "center", gap: 5, fontSize: "calc(12px * var(--font-scale))", flexShrink: 0 }}
        >
          <FilePlus2 size={14} aria-hidden="true" /> Altyazı seç
        </button>
        {current && (
          <>
            <span style={{ fontSize: "calc(12px * var(--font-scale))", color: "var(--text-heading)", fontWeight: 600, whiteSpace: "nowrap", marginLeft: 2 }}>
              {translationStatus.active && translationStatus.provider
                ? translationStatus.provider === "microsoft_translator"
                  ? "MS Translator"
                  : PROVIDER_LABELS[translationStatus.provider]
                : "Bağlı değil"}
            </span>
            <button type="button" disabled={busy} onClick={onOpenProviderModal} style={{ height: 30, padding: "0 8px", fontSize: "calc(12px * var(--font-scale))", whiteSpace: "nowrap" }}>
              {translationStatus.active ? "Değiştir" : "Çevirici"}
            </button>
            <select
              aria-label="Çeviri modu hedef dili"
              value={targetLang}
              disabled={busy}
              onChange={(e) => setTargetLang(e.target.value)}
              style={{ height: 30, padding: "1px 6px", fontSize: "calc(12px * var(--font-scale))" }}
            >
              {Object.entries(LANG_LABELS).map(([code, label]) => (
                <option key={code} value={code}>{label}</option>
              ))}
            </select>
            <button
              type="button"
              className="release-primary"
              disabled={busy || !cues[activeIndex]}
              onClick={() => void translateIndices([activeIndex], "Seçili satır")}
              style={{ height: 30, padding: "0 9px", fontSize: "calc(12px * var(--font-scale))", whiteSpace: "nowrap" }}
            >
              <Languages size={13} aria-hidden="true" /> Satırı çevir
            </button>
            {busy ? (
              <button
                type="button"
                onClick={() => { cancelRef.current = true; }}
                style={{ height: 30, padding: "0 9px", fontSize: "calc(12px * var(--font-scale))", whiteSpace: "nowrap" }}
              >
                <Square size={12} aria-hidden="true" /> Durdur ({batchProgress})
              </button>
            ) : (
              <button
                type="button"
                disabled={emptyCount === 0}
                onClick={() => {
                  const missing = cues.map((_, i) => i).filter((i) => !(drafts[i] ?? "").trim());
                  void translateIndices(missing, "Boş satırlar");
                }}
                style={{ height: 30, padding: "0 9px", fontSize: "calc(12px * var(--font-scale))", whiteSpace: "nowrap" }}
              >
                Boşları çevir ({emptyCount})
              </button>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={jumpNextEmpty}
              style={{ height: 30, padding: "0 9px", fontSize: "calc(12px * var(--font-scale))", whiteSpace: "nowrap" }}
            >
              <SkipForward size={13} aria-hidden="true" /> Sıradaki
            </button>
            <button
              type="button"
              disabled={busy || !cues[activeIndex]}
              onClick={() => handleCopyOriginal(activeIndex)}
              style={{ height: 30, padding: "0 9px", fontSize: "calc(12px * var(--font-scale))", whiteSpace: "nowrap" }}
            >
              <Copy size={13} aria-hidden="true" /> Kopyala
            </button>
            <button
              type="button"
              disabled={busy || translatedCount === 0}
              onClick={handleSwap}
              style={{ height: 30, padding: "0 9px", fontSize: "calc(12px * var(--font-scale))", whiteSpace: "nowrap" }}
            >
              <ArrowLeftRight size={13} aria-hidden="true" /> Takas
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => refInputRef.current?.click()}
              title="Sağ sütuna referans SRT dosyası yükle"
              style={{ height: 30, padding: "0 9px", fontSize: "calc(12px * var(--font-scale))", whiteSpace: "nowrap" }}
            >
              <FileText size={13} aria-hidden="true" /> Referans
            </button>
            <button
              type="button"
              disabled={busy || undoStack.length === 0}
              onClick={handleUndo}
              title="Geri al (Ctrl+Z)"
              aria-label="Geri al"
              style={{ height: 30, width: 30, minWidth: 30, padding: 0, display: "inline-flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}
            >
              <RotateCcw size={14} aria-hidden="true" />
            </button>
            <button
              type="button"
              disabled={busy || redoStack.length === 0}
              onClick={handleRedo}
              title="Yinele (Ctrl+Y)"
              aria-label="Yinele"
              style={{ height: 30, width: 30, minWidth: 30, padding: 0, display: "inline-flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}
            >
              <RotateCw size={14} aria-hidden="true" />
            </button>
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
            <div className="action-row" role="group" aria-label="Çeviri satır filtresi" style={{ gap: 4 }}>
              {([
                ["all", `Tümü (${cues.length})`],
                ["empty", `Boş (${emptyCount})`],
                ["done", `Çevrilen (${translatedCount})`],
              ] as const).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={filter === key}
                  onClick={() => setFilter(key)}
                  style={{ height: 25, padding: "0 8px", fontSize: "calc(11.5px * var(--font-scale))" }}
                >
                  {label}
                </button>
              ))}
            </div>
            <input
              type="text"
              aria-label="Çeviri tablosunda ara"
              placeholder="Orijinal veya çeviri içinde ara…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              style={{ flex: "1 1 140px", minWidth: 90, height: 25, padding: "2px 8px", fontSize: "calc(11.5px * var(--font-scale))", boxSizing: "border-box" }}
            />
            <select
              aria-label="Çeviri dosyası seç"
              value={current.id}
              disabled={busy}
              onChange={(e) => {
                setActiveId(e.target.value);
                setActiveIndex(0);
              }}
              style={{ height: 25, maxWidth: 230, padding: "1px 6px", fontSize: "calc(11.5px * var(--font-scale))" }}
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
            <span style={{ fontSize: "calc(11.5px * var(--font-scale))", color: "var(--text-muted)", whiteSpace: "nowrap" }}>
              <strong>{translatedCount}/{cues.length}</strong> (%{pct})
            </span>
          </div>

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

          {/* Side-by-side table */}
          <div style={{ flex: "1 1 auto", minHeight: 0, overflowY: "auto", border: "1px solid var(--border-subtle)", borderRadius: 7 }}>
            <table style={{ width: "100%", borderCollapse: "collapse", tableLayout: "fixed" }}>
              <thead style={{ position: "sticky", top: 0, zIndex: 2, background: "var(--bg-card-alt)" }}>
                <tr>
                  <th style={{ width: 42, padding: "5px 6px", textAlign: "left" }}>#</th>
                  <th style={{ width: 102, padding: "5px 6px", textAlign: "left" }}>Zaman</th>
                  <th style={{ padding: "5px 8px", textAlign: "left" }}>Orijinal Metin</th>
                  <th style={{ padding: "5px 8px", textAlign: "left" }}>Çeviri ({LANG_LABELS[targetLang] ?? targetLang})</th>
                  <th style={{ width: 46, padding: "5px 4px", textAlign: "center" }}>K/s</th>
                  <th style={{ width: 38, padding: "5px 4px", textAlign: "center" }} aria-label="Satır çevir" />
                </tr>
              </thead>
              <tbody>
                {visibleIndices.map((idx) => {
                  const cue = cues[idx];
                  const trVal = drafts[idx] ?? "";
                  const cps = calcCps(trVal || cue.text, cue.start, cue.end);
                  const isSelected = activeIndex === idx;
                  const cpsColor = cps > 25 ? "#b91c1c" : cps > 20 ? "#b45309" : "var(--text-muted)";
                  return (
                    <tr
                      key={idx}
                      onClick={() => setActiveIndex(idx)}
                      style={{
                        borderTop: "1px solid var(--border-subtle)",
                        background: isSelected ? "var(--bg-accent-soft, rgba(15, 118, 110, 0.08))" : undefined,
                      }}
                    >
                      <td style={{ padding: "4px 6px", verticalAlign: "top", fontSize: "calc(11.5px * var(--font-scale))", color: "var(--text-muted)" }}>
                        {idx + 1}
                      </td>
                      <td style={{ padding: "4px 6px", verticalAlign: "top", fontSize: "calc(10.5px * var(--font-scale))", color: "var(--text-muted)", whiteSpace: "nowrap" }}>
                        <div>{formatMs(cue.start)}</div>
                        <div>{formatMs(cue.end)}</div>
                      </td>
                      <td style={{ padding: "5px 8px", verticalAlign: "top", fontSize: "calc(12px * var(--font-scale))", lineHeight: 1.38, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
                        {cue.text}
                      </td>
                      <td style={{ padding: "3px 6px", verticalAlign: "top" }}>
                        <textarea
                          ref={(el) => {
                            if (el) textareaRefs.current.set(idx, el);
                            else textareaRefs.current.delete(idx);
                          }}
                          rows={Math.max(2, Math.min(4, (trVal || cue.text).split("\n").length))}
                          aria-label={`${idx + 1}. satır çevirisi`}
                          value={trVal}
                          disabled={busy}
                          placeholder="Çeviri yazın…"
                          onFocus={() => setActiveIndex(idx)}
                          onKeyDown={(e) => handleKeyDown(e, idx)}
                          onChange={(e) => {
                            const val = e.target.value;
                            if (!val) {
                              const copy = { ...drafts };
                              delete copy[idx];
                              updateCurrentDrafts(copy);
                            } else {
                              updateCurrentDrafts({ ...drafts, [idx]: val });
                            }
                          }}
                          style={{
                            width: "100%",
                            boxSizing: "border-box",
                            resize: "vertical",
                            fontFamily: "inherit",
                            fontSize: "calc(12px * var(--font-scale))",
                            lineHeight: 1.38,
                            padding: "3px 6px",
                            borderRadius: 5,
                            border: trVal.trim() ? "1px solid var(--accent-teal, #0f766e)" : "1px solid var(--border-subtle)",
                          }}
                        />
                      </td>
                      <td style={{ padding: "4px 4px", verticalAlign: "top", textAlign: "center", fontSize: "calc(11px * var(--font-scale))", fontWeight: cps > 20 ? 700 : 400, color: cpsColor }}>
                        {cps > 0 ? cps.toFixed(1) : "—"}
                      </td>
                      <td style={{ padding: "4px 4px", verticalAlign: "top", textAlign: "center" }}>
                        <button
                          type="button"
                          disabled={busy}
                          title={`${idx + 1}. satırı çevir`}
                          aria-label={`${idx + 1}. satırı çevir`}
                          onClick={(e) => {
                            e.stopPropagation();
                            setActiveIndex(idx);
                            void translateIndices([idx], `${idx + 1}. satır`);
                          }}
                          style={{ width: 26, height: 26, padding: 0, display: "inline-flex", alignItems: "center", justifyContent: "center" }}
                        >
                          <Languages size={13} aria-hidden="true" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
                {visibleIndices.length === 0 && (
                  <tr>
                    <td colSpan={6} style={{ padding: 18, textAlign: "center", color: "var(--text-muted)" }}>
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
                  <button type="button" disabled={busy || translatedCount === 0} onClick={() => setConfirmClear(true)}>
                    Çevirileri temizle
                  </button>
                  <button type="button" disabled={busy} onClick={handleRemoveCurrent}>
                    Kaldır
                  </button>
                </>
              )}
            </div>
            <div className="action-row" style={{ gap: 6 }}>
              <button
                type="button"
                className="release-primary"
                disabled={busy || translatedCount === 0}
                onClick={handleExportSrt}
              >
                <Save size={13} aria-hidden="true" /> Çeviriyi Farklı Kaydet
              </button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
