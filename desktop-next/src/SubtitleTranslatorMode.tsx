import { useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ArrowLeftRight, Copy, Languages, RotateCcw, RotateCw, Save, SkipForward, Square, Upload } from "lucide-react";
import {
  translateSubtitleCuesSession,
  type SubtitleCue,
  type TranslationProviderId,
  type TranslationSessionStatusDto,
} from "./services/native";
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

function formatMs(ms: number): string {
  const safe = Math.max(0, Math.round(ms));
  const h = Math.floor(safe / 3_600_000);
  const m = Math.floor((safe % 3_600_000) / 60_000);
  const s = Math.floor((safe % 60_000) / 1_000);
  const rem = safe % 1_000;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(rem).padStart(3, "0")}`;
}

function calcCps(text: string, startMs: number, endMs: number): number {
  const durMs = endMs - startMs;
  if (durMs <= 0) return 0;
  const plain = text.replace(/<[^>]+>/g, "").replace(/\{[^}]+\}/g, "").replace(/\s+/g, " ").trim();
  if (!plain) return 0;
  return plain.length / (durMs / 1000);
}

interface Props {
  hasDoc: boolean;
  fileName?: string;
  cues: SubtitleCue[];
  translationStatus: TranslationSessionStatusDto;
  onOpenSubtitle: () => void;
  onOpenProviderModal: () => void;
  onApplyToEditor: (nextCues: SubtitleCue[], count: number) => void;
  onSaveTranslatedCopy: (nextCues: SubtitleCue[], lang: string) => void;
  onStatus: (msg: string) => void;
}

export default function SubtitleTranslatorMode({
  hasDoc,
  fileName,
  cues,
  translationStatus,
  onOpenSubtitle,
  onOpenProviderModal,
  onApplyToEditor,
  onSaveTranslatedCopy,
  onStatus,
}: Props) {
  const [targetLang, setTargetLang] = useState("tr");
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [undoStack, setUndoStack] = useState<Array<Record<number, string>>>([]);
  const [redoStack, setRedoStack] = useState<Array<Record<number, string>>>([]);
  const [activeIndex, setActiveIndex] = useState(0);
  const [filter, setFilter] = useState<"all" | "empty" | "done">("all");
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [batchProgress, setBatchProgress] = useState<string>();
  const [confirmClear, setConfirmClear] = useState(false);
  const [notice, setNotice] = useState<string>();
  const cancelRef = useRef(false);
  const textareaRefs = useRef<Map<number, HTMLTextAreaElement>>(new Map());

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

  function commitDrafts(next: Record<number, string>) {
    setUndoStack((u) => [...u.slice(-49), drafts]);
    setRedoStack([]);
    setDrafts(next);
  }

  function handleUndo() {
    if (undoStack.length === 0) return;
    const prev = undoStack[undoStack.length - 1];
    setUndoStack((u) => u.slice(0, -1));
    setRedoStack((r) => [...r.slice(-49), drafts]);
    setDrafts(prev);
  }

  function handleRedo() {
    if (redoStack.length === 0) return;
    const next = redoStack[redoStack.length - 1];
    setRedoStack((r) => r.slice(0, -1));
    setUndoStack((u) => [...u.slice(-49), drafts]);
    setDrafts(next);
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
    if (cues.length === 0 || translatedCount === 0) return;
    const nextCues = cues.map((c, i) => {
      const tr = drafts[i];
      return tr !== undefined && tr.trim() ? { ...c, text: tr } : c;
    });
    const nextDrafts: Record<number, string> = {};
    cues.forEach((c, i) => {
      if ((drafts[i] ?? "").trim()) {
        nextDrafts[i] = c.text;
      }
    });
    onApplyToEditor(nextCues, translatedCount);
    commitDrafts(nextDrafts);
    setNotice(`${translatedCount} satırda orijinal ve çeviri yer değiştirildi.`);
  }

  function handleCopyOriginal(index: number) {
    const src = cues[index]?.text ?? "";
    if (!src) return;
    commitDrafts({ ...drafts, [index]: src });
    focusRow(index);
  }

  async function translateIndices(indices: number[], label: string) {
    if (indices.length === 0) return;
    if (!translationStatus.active) {
      onOpenProviderModal();
      return;
    }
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
        const translated = await translateSubtitleCuesSession(cues, batch, targetLang);
        for (const idx of batch) {
          if (translated[idx]?.text !== undefined) {
            working[idx] = translated[idx].text;
          }
        }
        done += batch.length;
        setDrafts({ ...working });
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

  function buildTranslatedCues(): SubtitleCue[] {
    return cues.map((c, i) => {
      const tr = drafts[i];
      return tr !== undefined && tr.trim().length > 0 ? { ...c, text: tr } : c;
    });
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

  if (!hasDoc) {
    return (
      <section
        className="release-data-panel studio-subpanel"
        aria-label="Çeviri Modu"
        style={{
          margin: 0,
          maxHeight: "none",
          flex: "1 1 auto",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 10,
          padding: 24,
        }}
      >
        <Languages size={28} aria-hidden="true" style={{ color: "var(--accent-teal, #0f766e)" }} />
        <strong style={{ fontSize: "calc(14px * var(--font-scale))" }}>Yan Yana Çeviri Modu</strong>
        <p className="operation-hint" style={{ margin: 0, textAlign: "center", maxWidth: 460 }}>
          Subtitle Workshop benzeri yan yana çeviri ekranı için önce bir SRT/SUB altyazı dosyası seçin veya Düzenleme sekmesine sürükleyip bırakın.
        </p>
        <button type="button" className="release-primary" onClick={onOpenSubtitle}>
          <Upload size={14} aria-hidden="true" /> Altyazı seç
        </button>
      </section>
    );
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
        padding: "7px 10px 8px",
        overflow: "hidden",
        boxSizing: "border-box",
      }}
    >
      {/* Top toolbar */}
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6, flexShrink: 0 }}>
        <span style={{ fontSize: "calc(11.5px * var(--font-scale))", color: "var(--text-muted)" }}>
          Çevirici:{" "}
          <strong style={{ color: "var(--text-heading)" }}>
            {translationStatus.active && translationStatus.provider
              ? PROVIDER_LABELS[translationStatus.provider]
              : "Bağlı değil"}
          </strong>
        </span>
        <button type="button" disabled={busy} onClick={onOpenProviderModal} style={{ height: 28, padding: "0 8px" }}>
          {translationStatus.active ? "Değiştir" : "Çevirici seç"}
        </button>
        <select
          aria-label="Çeviri modu hedef dili"
          value={targetLang}
          disabled={busy}
          onChange={(e) => setTargetLang(e.target.value)}
          style={{ height: 28, padding: "2px 6px" }}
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
          style={{ height: 28, padding: "0 9px" }}
        >
          <Languages size={13} aria-hidden="true" /> Satırı çevir
        </button>
        {busy ? (
          <button
            type="button"
            onClick={() => { cancelRef.current = true; }}
            style={{ height: 28, padding: "0 9px" }}
          >
            <Square size={12} aria-hidden="true" /> Durdur ({batchProgress})
          </button>
        ) : (
          <button
            type="button"
            disabled={emptyCount === 0}
            title="Çevrilmemiş tüm satırları sırayla çevirir"
            onClick={() => {
              const missing = cues.map((_, i) => i).filter((i) => !(drafts[i] ?? "").trim());
              void translateIndices(missing, "Boş satırlar");
            }}
            style={{ height: 28, padding: "0 9px" }}
          >
            Boşları çevir ({emptyCount})
          </button>
        )}
        <button
          type="button"
          disabled={busy}
          title="Sıradaki çevrilmemiş satıra atla"
          onClick={jumpNextEmpty}
          style={{ height: 28, padding: "0 8px" }}
        >
          <SkipForward size={13} aria-hidden="true" /> Sıradaki boş
        </button>
        <button
          type="button"
          disabled={busy || !cues[activeIndex]}
          title="Orijinal metni çeviri kutusuna kopyala"
          onClick={() => handleCopyOriginal(activeIndex)}
          style={{ height: 28, padding: "0 8px" }}
        >
          <Copy size={13} aria-hidden="true" /> Kopyala
        </button>
        <button
          type="button"
          disabled={busy || translatedCount === 0}
          title="Orijinal ve çeviri metinlerini yer değiştir (Swap)"
          onClick={handleSwap}
          style={{ height: 28, padding: "0 8px" }}
        >
          <ArrowLeftRight size={13} aria-hidden="true" /> Yer değiştir
        </button>
        <button type="button" disabled={busy || undoStack.length === 0} onClick={handleUndo} title="Geri al (Ctrl+Z)" style={{ height: 28, width: 28, padding: 0 }}>
          <RotateCcw size={13} aria-hidden="true" />
        </button>
        <button type="button" disabled={busy || redoStack.length === 0} onClick={handleRedo} title="Yinele (Ctrl+Y)" style={{ height: 28, width: 28, padding: 0 }}>
          <RotateCw size={13} aria-hidden="true" />
        </button>
      </div>

      {/* Filter & progress strip */}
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
          style={{ flex: "1 1 160px", minWidth: 100, height: 25, padding: "2px 8px", fontSize: "calc(11.5px * var(--font-scale))", boxSizing: "border-box" }}
        />
        <span style={{ fontSize: "calc(11.5px * var(--font-scale))", color: "var(--text-muted)", whiteSpace: "nowrap" }}>
          {fileName ? `${fileName} · ` : ""}<strong>{translatedCount}/{cues.length}</strong> (%{pct})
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
                        setDrafts((cur) => {
                          if (!val) {
                            const copy = { ...cur };
                            delete copy[idx];
                            return copy;
                          }
                          return { ...cur, [idx]: val };
                        });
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
            <button type="button" disabled={busy || translatedCount === 0} onClick={() => setConfirmClear(true)}>
              Çevirileri temizle
            </button>
          )}
        </div>
        <div className="action-row" style={{ gap: 6 }}>
          <button
            type="button"
            disabled={busy || translatedCount === 0}
            onClick={() => onApplyToEditor(buildTranslatedCues(), translatedCount)}
          >
            Düzenlemeye aktar ({translatedCount})
          </button>
          <button
            type="button"
            className="release-primary"
            disabled={busy || translatedCount === 0}
            onClick={() => onSaveTranslatedCopy(buildTranslatedCues(), targetLang)}
          >
            <Save size={13} aria-hidden="true" /> Çeviriyi Farklı Kaydet
          </button>
        </div>
      </div>
    </section>
  );
}
