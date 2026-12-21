import { useEffect, useRef, useState } from "react";
import { Redo2, Trash2, Undo2 } from "lucide-react";
import { formatTimestampMs } from "./VirtualizedSubtitleTable";
import type { SubtitleCue } from "./services/native";

type FormatTab = "Biçim" | "Renk" | "Konum" | "İşaret" | "Simge" | "Düzen";
type ApplyScope = "full" | "selection" | "cursor" | "start" | "end";

interface Props {
  cue?: SubtitleCue;
  cueIndex: number;
  busy: boolean;
  parseTimestampMs: (raw: string) => number | null;
  onUpdateCue: (startMs: number, endMs: number, text: string) => void;
  onInsertEmptyCue: (position: "before" | "after") => void;
  onDeleteCue?: () => void;
  canDeleteCue?: boolean;
  undoCount?: number;
  redoCount?: number;
  onUndo?: () => void;
  onRedo?: () => void;
  onTranslateCue?: () => void;
  translationActive: boolean;
  onError: (msg: string) => void;
}

const FORMAT_TABS: FormatTab[] = ["Biçim", "Renk", "Konum", "İşaret", "Simge", "Düzen"];

function wrapLinesAt42(text: string): string {
  const flat = text.replace(/\s+/g, " ").trim();
  if (flat.length <= 42) return flat;
  const words = flat.split(" ");
  let line1 = "";
  let idx = 0;
  for (; idx < words.length; idx++) {
    const next = line1 ? `${line1} ${words[idx]}` : words[idx];
    if (next.length > 42 && line1) break;
    line1 = next;
  }
  const line2 = words.slice(idx).join(" ");
  return line2 ? `${line1}\n${line2}` : line1;
}

function toTurkishTitleCase(text: string): string {
  return text
    .split(/(\s+)/)
    .map((part) => {
      if (!part.trim()) return part;
      const chars = Array.from(part);
      return chars[0].toLocaleUpperCase("tr-TR") + chars.slice(1).join("").toLocaleLowerCase("tr-TR");
    })
    .join("");
}

export default function SubtitleCueEditor({
  cue,
  cueIndex,
  busy,
  parseTimestampMs,
  onUpdateCue,
  onInsertEmptyCue,
  onDeleteCue,
  canDeleteCue = true,
  undoCount = 0,
  redoCount = 0,
  onUndo,
  onRedo,
  onTranslateCue,
  translationActive,
  onError,
}: Props) {
  const [startText, setStartText] = useState(cue ? formatTimestampMs(cue.start) : "");
  const [endText, setEndText] = useState(cue ? formatTimestampMs(cue.end) : "");
  const [bodyText, setBodyText] = useState(cue?.text ?? "");
  const [menuOpen, setMenuOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<FormatTab>("Biçim");
  const [scope, setScope] = useState<ApplyScope>("full");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setStartText(cue ? formatTimestampMs(cue.start) : "");
    setEndText(cue ? formatTimestampMs(cue.end) : "");
    setBodyText(cue?.text ?? "");
  }, [cue?.start, cue?.end, cue?.text, cueIndex]);

  useEffect(() => {
    if (!menuOpen) return;
    const onPointerDown = (e: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    window.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [menuOpen]);

  function applyTransform(transform: (input: string) => string, insertToken?: string) {
    const el = textareaRef.current;
    const selStart = el?.selectionStart ?? 0;
    const selEnd = el?.selectionEnd ?? 0;
    let next = bodyText;

    if (insertToken !== undefined) {
      if (scope === "start") {
        next = `${insertToken}${bodyText}`;
      } else if (scope === "end") {
        next = `${bodyText}${insertToken}`;
      } else if (scope === "selection" && selEnd > selStart) {
        next = bodyText.slice(0, selStart) + insertToken + bodyText.slice(selEnd);
      } else if (scope === "cursor") {
        next = bodyText.slice(0, selStart) + insertToken + bodyText.slice(selStart);
      } else {
        next = `${bodyText}${bodyText && !bodyText.endsWith(" ") ? " " : ""}${insertToken}`;
      }
    } else if (scope === "selection" && selEnd > selStart) {
      const selected = bodyText.slice(selStart, selEnd);
      next = bodyText.slice(0, selStart) + transform(selected) + bodyText.slice(selEnd);
    } else if (scope === "cursor") {
      next = bodyText.slice(0, selStart) + transform("") + bodyText.slice(selStart);
    } else {
      next = transform(bodyText);
    }

    setBodyText(next);
    setMenuOpen(false);
    if (cue) {
      const parsedStart = parseTimestampMs(startText) ?? cue.start;
      const parsedEnd = parseTimestampMs(endText) ?? cue.end;
      if (parsedEnd > parsedStart) {
        onUpdateCue(parsedStart, parsedEnd, next);
      }
    }
  }

  function applyPositionTag(tag: string | null) {
    const stripped = bodyText.replace(/^\{\\an[1-9]\}/i, "");
    const next = tag ? `${tag}${stripped}` : stripped;
    setBodyText(next);
    setMenuOpen(false);
    if (cue) {
      const parsedStart = parseTimestampMs(startText) ?? cue.start;
      const parsedEnd = parseTimestampMs(endText) ?? cue.end;
      if (parsedEnd > parsedStart) {
        onUpdateCue(parsedStart, parsedEnd, next);
      }
    }
  }

  function nudgeTime(which: "start" | "end", deltaMs: number) {
    if (!cue) return;
    const curStart = parseTimestampMs(startText) ?? cue.start;
    const curEnd = parseTimestampMs(endText) ?? cue.end;
    let nextStart = curStart;
    let nextEnd = curEnd;
    if (which === "start") {
      nextStart = Math.max(0, curStart + deltaMs);
      if (nextStart >= nextEnd) nextEnd = nextStart + 100;
    } else {
      nextEnd = Math.max(curStart + 100, curEnd + deltaMs);
    }
    setStartText(formatTimestampMs(nextStart));
    setEndText(formatTimestampMs(nextEnd));
    onUpdateCue(nextStart, nextEnd, bodyText);
  }

  if (!cue) {
    return (
      <section className="studio-inspector studio-selected-cue-panel" aria-label="Seçili satır">
        <h2>Seçili Satır</h2>
        <p>Tablodan bir satır seç.</p>
      </section>
    );
  }

  return (
    <section className="studio-inspector studio-selected-cue-panel" aria-label="Seçili satır">
      <h2>Seçili Satır · {cueIndex + 1}</h2>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          const parsedStart = parseTimestampMs(startText);
          const parsedEnd = parseTimestampMs(endText);
          if (parsedStart === null || parsedEnd === null || parsedEnd <= parsedStart) {
            onError("Başlangıç/Bitiş biçimi SS:DD:SN,mmm olmalı ve bitiş başlangıçtan büyük olmalıdır.");
            return;
          }
          onUpdateCue(parsedStart, parsedEnd, bodyText);
        }}
      >
        <div className="studio-cue-top-grid">
          <div className="studio-cue-time-col">
            <label htmlFor="studio-cue-start">Başlangıç</label>
            <div className="studio-time-input-wrap">
              <input id="studio-cue-start" name="start" value={startText} onChange={(e) => setStartText(e.target.value)} disabled={busy} />
              <div className="studio-time-stepper" role="group" aria-label="Başlangıç süresi ±100 ms">
                <button type="button" disabled={busy} title="Başlangıcı 100 ms azalt" aria-label="Başlangıç −100 ms" onClick={() => nudgeTime("start", -100)}>−</button>
                <button type="button" disabled={busy} title="Başlangıcı 100 ms artır" aria-label="Başlangıç +100 ms" onClick={() => nudgeTime("start", 100)}>+</button>
              </div>
            </div>
          </div>
          <div className="studio-cue-time-col">
            <label htmlFor="studio-cue-end">Bitiş</label>
            <div className="studio-time-input-wrap">
              <input id="studio-cue-end" name="end" value={endText} onChange={(e) => setEndText(e.target.value)} disabled={busy} />
              <div className="studio-time-stepper" role="group" aria-label="Bitiş süresi ±100 ms">
                <button type="button" disabled={busy} title="Bitişi 100 ms azalt" aria-label="Bitiş −100 ms" onClick={() => nudgeTime("end", -100)}>−</button>
                <button type="button" disabled={busy} title="Bitişi 100 ms artır" aria-label="Bitiş +100 ms" onClick={() => nudgeTime("end", 100)}>+</button>
              </div>
            </div>
          </div>
          <label className="studio-cue-text-field">
            Metin
            <textarea
              ref={textareaRef}
              name="text"
              rows={2}
              className={!bodyText.includes("\n") ? "is-single-line" : undefined}
              value={bodyText}
              onChange={(e) => setBodyText(e.target.value)}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
              disabled={busy}
            />
          </label>
        </div>

        <div className="action-row studio-cue-actions" ref={popoverRef}>
          <div className="studio-cue-format-actions">
          <div className="studio-format-anchor">
            <button
              type="button"
              disabled={busy}
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((v) => !v)}
            >
              Metin işlemi seç ▾
            </button>
            {menuOpen && (
              <div className="studio-format-popover" role="dialog" aria-label="Metin biçimlendirme menüsü">
                <div className="studio-format-tabs">
                  {FORMAT_TABS.map((tab) => (
                    <button
                      key={tab}
                      type="button"
                      className={activeTab === tab ? "is-active" : undefined}
                      onClick={() => setActiveTab(tab)}
                    >
                      {tab}
                    </button>
                  ))}
                </div>
                <div className={`studio-format-grid${activeTab === "Konum" ? " is-konum" : ""}`}>
                  {activeTab === "Biçim" && (
                    <>
                      <button type="button" onClick={() => applyTransform((t) => `<i>${t}</i>`)}><em>İtalik</em></button>
                      <button type="button" onClick={() => applyTransform((t) => `<b>${t}</b>`)}><strong>Kalın</strong></button>
                      <button type="button" onClick={() => applyTransform((t) => `<u>${t}</u>`)}><u>Altı çizili</u></button>
                      <button type="button" onClick={() => applyTransform((t) => `<b><i>${t}</i></b>`)}><strong><em>Kalın+italik</em></strong></button>
                      <button type="button" onClick={() => applyTransform((t) => `<s>${t}</s>`)}><s>Üstü çizili</s></button>
                      <button type="button" onClick={() => applyTransform((t) => `<i><u>${t}</u></i>`)}><em><u>İtalik+çizili</u></em></button>
                      <button type="button" onClick={() => applyTransform((t) => `<font size="14">${t}</font>`)}><span className="fmt-prev-sm">Aa</span> Küçük</button>
                      <button type="button" onClick={() => applyTransform((t) => `<font size="24">${t}</font>`)}><span className="fmt-prev-lg">Aa</span> Büyük</button>
                      <button type="button" onClick={() => applyTransform((t) => t.replace(/<\/?(?:i|b|u|s|font)(?:\s+[^>]*)?>/gi, ""))}>
                        ✕ Biçimi kaldır
                      </button>
                    </>
                  )}
                  {activeTab === "Renk" && (
                    <>
                      <button type="button" onClick={() => applyTransform((t) => `<font color="#ffff00">${t}</font>`)}><span className="fmt-swatch" style={{ background: "#ffff00" }} aria-hidden="true" /> Sarı</button>
                      <button type="button" onClick={() => applyTransform((t) => `<font color="#00ffff">${t}</font>`)}><span className="fmt-swatch" style={{ background: "#00ffff" }} aria-hidden="true" /> Camgöbeği</button>
                      <button type="button" onClick={() => applyTransform((t) => `<font color="#00ff00">${t}</font>`)}><span className="fmt-swatch" style={{ background: "#00ff00" }} aria-hidden="true" /> Yeşil</button>
                      <button type="button" onClick={() => applyTransform((t) => `<font color="#ff0000">${t}</font>`)}><span className="fmt-swatch" style={{ background: "#ff0000" }} aria-hidden="true" /> Kırmızı</button>
                      <button type="button" onClick={() => applyTransform((t) => `<font color="#ffa500">${t}</font>`)}><span className="fmt-swatch" style={{ background: "#ffa500" }} aria-hidden="true" /> Turuncu</button>
                      <button type="button" onClick={() => applyTransform((t) => `<font color="#66ccff">${t}</font>`)}><span className="fmt-swatch" style={{ background: "#66ccff" }} aria-hidden="true" /> Açık mavi</button>
                      <button type="button" onClick={() => applyTransform((t) => `<font color="#ff80cc">${t}</font>`)}><span className="fmt-swatch" style={{ background: "#ff80cc" }} aria-hidden="true" /> Pembe</button>
                      <button type="button" onClick={() => applyTransform((t) => `<font color="#cccccc">${t}</font>`)}><span className="fmt-swatch" style={{ background: "#cccccc" }} aria-hidden="true" /> Gri</button>
                      <button type="button" onClick={() => applyTransform((t) => t.replace(/<\/?font(?:\s+[^>]*)?>/gi, ""))}>✕ Rengi kaldır</button>
                    </>
                  )}
                  {activeTab === "Konum" && (
                    <>
                      <button type="button" onClick={() => applyPositionTag("{\\an7}")}>↖ Üst sol</button>
                      <button type="button" onClick={() => applyPositionTag("{\\an8}")}>↑ Üst orta</button>
                      <button type="button" onClick={() => applyPositionTag("{\\an9}")}>↗ Üst sağ</button>
                      <button type="button" onClick={() => applyPositionTag("{\\an4}")}>← Orta sol</button>
                      <button type="button" onClick={() => applyPositionTag("{\\an5}")}>• Orta</button>
                      <button type="button" onClick={() => applyPositionTag("{\\an6}")}>→ Orta sağ</button>
                      <button type="button" onClick={() => applyPositionTag("{\\an1}")}>↙ Alt sol</button>
                      <button type="button" onClick={() => applyPositionTag("{\\an2}")}>↓ Alt orta</button>
                      <button type="button" onClick={() => applyPositionTag("{\\an3}")}>↘ Alt sağ</button>
                      <button type="button" className="studio-format-pos-clear" onClick={() => applyPositionTag(null)}>✕ Konumu kaldır</button>
                    </>
                  )}
                  {activeTab === "İşaret" && (
                    <>
                      <button type="button" onClick={() => applyTransform((t) => t.split("\n").map((l) => (l.startsWith("- ") ? l : `- ${l}`)).join("\n"))}>
                        - Tire ekle
                      </button>
                      <button type="button" onClick={() => applyTransform((t) => `(${t})`)}>( ) Parantez</button>
                      <button type="button" onClick={() => applyTransform((t) => `[${t}]`)}>[ ] Köşeli</button>
                      <button type="button" onClick={() => applyTransform((t) => `"${t}"`)}>" " Tırnak</button>
                      <button type="button" onClick={() => applyTransform((t) => `'${t}'`)}>' ' Tek tırnak</button>
                      <button type="button" onClick={() => applyTransform((t) => `♪ ${t} ♪`)}>♪ Müzik ♪</button>
                      <button type="button" onClick={() => applyTransform((t) => t.endsWith("…") ? t : `${t}…`)}>… Üç nokta</button>
                      <button type="button" onClick={() => applyTransform((t) => t.split("\n").map((l) => l.replace(/^\s*[-–—]\s*/, "")).join("\n"))}>
                        ✕ Tire kaldır
                      </button>
                      <button type="button" onClick={() => applyTransform((t) => t.replace(/^[\s(["'«]+|[\s)\]"'»]+$/g, ""))}>
                        ✕ İşaret sil
                      </button>
                    </>
                  )}
                  {activeTab === "Simge" && (
                    <>
                      {["♪", "♫", "—", "…", "«»", "•", "°", "€", "£"].map((sym) => (
                        <button key={sym} type="button" className="fmt-sym-btn" onClick={() => applyTransform((t) => t, sym)}>
                          {sym}
                        </button>
                      ))}
                    </>
                  )}
                  {activeTab === "Düzen" && (
                    <>
                      <button type="button" onClick={() => applyTransform((t) => t.toLocaleUpperCase("tr-TR"))}>BÜYÜK</button>
                      <button type="button" onClick={() => applyTransform((t) => t.toLocaleLowerCase("tr-TR"))}>küçük</button>
                      <button type="button" onClick={() => applyTransform(toTurkishTitleCase)}>İlk Harf</button>
                      <button type="button" onClick={() => applyTransform((t) => {
                        const lower = t.toLocaleLowerCase("tr-TR");
                        return lower.replace(/^(\s*[-–—]?\s*)(\p{L})/u, (_, p: string, ch: string) => `${p}${ch.toLocaleUpperCase("tr-TR")}`);
                      })}>Cümle düzeni</button>
                      <button type="button" onClick={() => applyTransform(wrapLinesAt42)}>↵ Böl (42)</button>
                      <button type="button" onClick={() => applyTransform((t) => t.replace(/\s*\n\s*/g, " ").trim())}>— Tek satır</button>
                      <button type="button" onClick={() => applyTransform((t) => t.split("\n").reverse().join("\n"))}>⇅ Çevir</button>
                      <button type="button" onClick={() => applyTransform((t) => t.split("\n").map((l) => l.replace(/[ \t]{2,}/g, " ").trim()).join("\n"))}>
                        ␣ Boşluk sil
                      </button>
                      <button type="button" onClick={() => applyTransform((t) => t.replace(/\{\\[^}]*\}|<[^>]+>/g, "").trim())}>
                        &lt;/&gt; Etiket sil
                      </button>
                    </>
                  )}
                </div>
                <p className="studio-format-hint">
                  Bir seçeneğe tıklayınca uygulanır. Esc veya dışarı tıklayarak kapatın.
                </p>
              </div>
            )}
          </div>

          <select
            aria-label="Uygulama yeri"
            value={scope}
            onChange={(e) => setScope(e.target.value as ApplyScope)}
            disabled={busy}
          >
            <option value="full">Satırın tamamı</option>
            <option value="selection">Seçili metin</option>
            <option value="cursor">İmleç konumu</option>
            <option value="start">Metnin başı</option>
            <option value="end">Metnin sonu</option>
          </select>

          </div>
          <div className="studio-cue-insert-actions">
            <button type="button" disabled={busy} onClick={() => onInsertEmptyCue("before")}
              aria-label="Önüne boş satır" title="Önüne boş satır ekle">
              ↑ Önüne ekle
            </button>
            <button type="button" disabled={busy} onClick={() => onInsertEmptyCue("after")}
              aria-label="Sonrasına boş satır" title="Sonrasına boş satır ekle">
              ↓ Sonrasına ekle
            </button>
          </div>
          {translationActive && onTranslateCue && (
            <button type="button" disabled={busy} aria-label="Seçili satırı çevir" title="Seçili satırı çevir" onClick={onTranslateCue}>
              Çevir
            </button>
          )}
          <div className="studio-cue-commit-actions">
          <button className="release-primary" type="submit" disabled={busy}
            aria-label="Satırı güncelle" title="Satırı güncelle">
            <span className="studio-cue-save-full">Satırı güncelle</span>
            <span className="studio-cue-save-short">Güncelle</span>
          </button>
          {onDeleteCue && (
            <button
              type="button"
              className="studio-danger-btn"
              aria-label="Satırı sil"
              disabled={busy || !canDeleteCue}
              title={canDeleteCue ? "Seçili altyazı satırını sil (Ctrl+Z ile geri alınabilir)" : "Son kalan satır silinemez"}
              onClick={onDeleteCue}
            >
              <Trash2 size={13} aria-hidden="true" /> <span>Satırı sil</span>
            </button>
          )}
          {onUndo && onRedo && (
            <>
              <span className="studio-ribbon-sep" aria-hidden="true" />
              <button
                type="button"
                className="studio-ribbon-icon-btn"
                aria-label={`Geri al (${undoCount})`}
                title={`Geri al (${undoCount}) · Ctrl+Z`}
                disabled={busy || undoCount === 0}
                onClick={onUndo}
              >
                <Undo2 size={13} aria-hidden="true" /> <span>Geri al ({undoCount})</span>
              </button>
              <button
                type="button"
                className="studio-ribbon-icon-btn"
                aria-label={`Yinele (${redoCount})`}
                title={`Yinele (${redoCount}) · Ctrl+Y`}
                disabled={busy || redoCount === 0}
                onClick={onRedo}
              >
                <Redo2 size={13} aria-hidden="true" /> <span>Yinele ({redoCount})</span>
              </button>
            </>
          )}
          </div>
        </div>
      </form>
    </section>
  );
}
