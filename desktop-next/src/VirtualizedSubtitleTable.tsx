import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { SubtitleCue } from "./services/native";

const ROW_HEIGHT = 40;
const VIEWPORT_HEIGHT = 360;
const OVERSCAN = 6;

export function formatTimestampMs(ms: number): string {
  const clamped = Math.max(0, Math.trunc(ms));
  const hours = Math.floor(clamped / 3_600_000);
  const minutes = Math.floor((clamped % 3_600_000) / 60_000);
  const seconds = Math.floor((clamped % 60_000) / 1000);
  const millis = clamped % 1000;
  return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")},${String(millis).padStart(3, "0")}`;
}

interface Props {
  showTimingColumns?: boolean;
  onToggleTimingColumns?: () => void;
  showCpsColumn?: boolean;
  onToggleCpsColumn?: () => void;
  markedCues?: Set<SubtitleCue>;
  onToggleMark?: (cue: SubtitleCue) => void;
  onJumpToMarked?: (index: number) => void;
  cues: SubtitleCue[];
  selectedIndex: number;
  onSelectIndex: (index: number) => void;
  onStartEditing?: (index: number) => void;
  onUpdateCueText?: (index: number, nextText: string) => void;
  label?: string;
  readOnly?: boolean;
  reveal?: { index: number };
  followSelection?: boolean;
  multiSelection?: {
    indices: ReadonlySet<number>;
    onChange: (indices: Set<number>) => void;
  };
}

export default function VirtualizedSubtitleTable({
  showTimingColumns = false,
  onToggleTimingColumns,
  showCpsColumn = true,
  onToggleCpsColumn,
  markedCues,
  onToggleMark,
  onJumpToMarked,
  cues,
  selectedIndex,
  onSelectIndex,
  onStartEditing,
  onUpdateCueText,
  label = "Altyazı satır tablosu",
  readOnly = false,
  reveal,
  followSelection = false,
  multiSelection,
}: Props) {
  const [compact, setCompact] = useState(() => window.matchMedia?.("(max-width: 1150px)").matches ?? false);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewportHeight, setViewportHeight] = useState(VIEWPORT_HEIGHT);
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [draftText, setDraftText] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<{ anchor: number; last: number; base: ReadonlySet<number> } | undefined>(undefined);
  const canMultiSelect = Boolean(multiSelection);
  const suppressClick = useRef(false);
  const dragFrame = useRef(0);
  const latestSelection = useRef(multiSelection);

  useEffect(() => { latestSelection.current = multiSelection; }, [multiSelection]);

  const stopDrag = useCallback(() => {
    dragRef.current = undefined;
    window.cancelAnimationFrame(dragFrame.current);
    dragFrame.current = 0;
  }, []);

  const extendSelection = useCallback((index: number) => {
    const drag = dragRef.current;
    const selection = latestSelection.current;
    if (!drag || !selection || drag.last === index) return;
    drag.last = index;
    suppressClick.current = true;
    const next = new Set(drag.base);
    const first = Math.min(drag.anchor, index);
    const last = Math.max(drag.anchor, index);
    for (let row = first; row <= last; row++) next.add(row);
    selection.onChange(next);
  }, []);

  useEffect(() => {
    if (!canMultiSelect) return;
    function trackDrag(event: MouseEvent) {
      if (!dragRef.current) return;
      const viewport = containerRef.current;
      if (!viewport) return;
      const { top, bottom } = viewport.getBoundingClientRect();
      const headerHeight = viewport.querySelector("thead")?.offsetHeight ?? 0;
      const direction = event.clientY < top + headerHeight + 14 ? -1 : event.clientY > bottom - 14 ? 1 : 0;
      window.cancelAnimationFrame(dragFrame.current);
      if (direction === 0) return;

      function scrollAndSelect() {
        if (!viewport || !dragRef.current) return;
        const before = viewport.scrollTop;
        viewport.scrollTop += direction * 12;
        if (viewport.scrollTop === before) return;
        const edge = direction < 0 ? viewport.scrollTop : viewport.scrollTop + viewport.clientHeight - headerHeight - 1;
        extendSelection(Math.max(0, Math.min(cues.length - 1, Math.floor(edge / ROW_HEIGHT))));
        dragFrame.current = window.requestAnimationFrame(scrollAndSelect);
      }
      dragFrame.current = window.requestAnimationFrame(scrollAndSelect);
    }
    window.addEventListener("mousemove", trackDrag);
    window.addEventListener("mouseup", stopDrag);
    window.addEventListener("blur", stopDrag);
    return () => {
      stopDrag();
      window.removeEventListener("mousemove", trackDrag);
      window.removeEventListener("mouseup", stopDrag);
      window.removeEventListener("blur", stopDrag);
    };
  }, [canMultiSelect, cues.length, extendSelection, stopDrag]);

  useEffect(() => {
    const viewport = containerRef.current;
    if (!viewport || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      if (viewport.clientHeight > 0) setViewportHeight(viewport.clientHeight);
    });
    observer.observe(viewport);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const query = window.matchMedia?.("(max-width: 1150px)");
    if (!query) return;
    const update = () => setCompact(query.matches);
    query.addEventListener("change", update);
    update();
    return () => query.removeEventListener("change", update);
  }, []);

  const { startIndex, endIndex, topSpacerPx, bottomSpacerPx } = useMemo(() => {
    const total = cues.length;
    if (total === 0) {
      return { startIndex: 0, endIndex: 0, topSpacerPx: 0, bottomSpacerPx: 0 };
    }
    const rawStart = Math.floor(scrollTop / ROW_HEIGHT);
    const visibleCount = Math.ceil(viewportHeight / ROW_HEIGHT);
    const start = Math.max(0, rawStart - OVERSCAN);
    const end = Math.min(total, rawStart + visibleCount + OVERSCAN);
    return {
      startIndex: start,
      endIndex: end,
      topSpacerPx: start * ROW_HEIGHT,
      bottomSpacerPx: Math.max(0, (total - end) * ROW_HEIGHT),
    };
  }, [cues.length, scrollTop, viewportHeight]);

  const scrollRowIntoView = useCallback((targetIdx: number, center = false) => {
    const el = containerRef.current;
    if (!el) return;
    const viewHeight = el.clientHeight > 60 ? el.clientHeight : VIEWPORT_HEIGHT;
    const headerHeight = el.querySelector("thead")?.offsetHeight ?? 0;
    const rowTop = headerHeight + targetIdx * ROW_HEIGHT;
    const rowBottom = rowTop + ROW_HEIGHT;
    if (center) {
      const centered = Math.max(0, rowTop - Math.floor((viewHeight - ROW_HEIGHT) / 2));
      el.scrollTop = centered;
      setScrollTop(centered);
      window.requestAnimationFrame(() => {
        const selectedEl = el.querySelector<HTMLTableRowElement>(`tr[aria-rowindex="${targetIdx + 1}"]`);
        if (selectedEl && typeof selectedEl.scrollIntoView === "function") {
          selectedEl.scrollIntoView({ block: "center", behavior: "instant" });
          setScrollTop(el.scrollTop);
        }
      });
      return;
    }
    if (rowTop < el.scrollTop + headerHeight) {
      const nextScroll = rowTop - headerHeight;
      el.scrollTop = nextScroll;
      setScrollTop(nextScroll);
    } else if (rowBottom > el.scrollTop + viewHeight) {
      const nextScroll = Math.max(0, rowBottom - viewHeight);
      el.scrollTop = nextScroll;
      setScrollTop(nextScroll);
    }
  }, []);

  useEffect(() => {
    if (!reveal || reveal.index < 0 || reveal.index >= cues.length) return;
    scrollRowIntoView(reveal.index, true);
    containerRef.current?.focus();
  }, [reveal, cues.length, scrollRowIntoView]);

  useEffect(() => {
    if (followSelection && editingIndex === null && selectedIndex >= 0 && selectedIndex < cues.length) {
      scrollRowIntoView(selectedIndex);
    }
  }, [followSelection, editingIndex, selectedIndex, cues.length, scrollRowIntoView]);

  function startEditing(idx: number) {
    if (readOnly || !cues[idx]) return;
    setEditingIndex(idx);
    setDraftText(cues[idx].text);
    onStartEditing?.(idx);
  }

  useEffect(() => { if (readOnly) setEditingIndex(null); }, [readOnly]);

  function commitEditing() {
    if (!readOnly && editingIndex !== null && onUpdateCueText) {
      onUpdateCueText(editingIndex, draftText);
    }
    setEditingIndex(null);
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLDivElement>) {
    if (cues.length === 0 || editingIndex !== null) return;
    if (event.key === "Escape" && multiSelection) {
      event.preventDefault();
      stopDrag();
      multiSelection.onChange(new Set());
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      const next = Math.min(cues.length - 1, selectedIndex + 1);
      onSelectIndex(next);
      scrollRowIntoView(next);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      const prev = Math.max(0, selectedIndex - 1);
      onSelectIndex(prev);
      scrollRowIntoView(prev);
    } else if (event.key === "PageDown") {
      event.preventDefault();
      const next = Math.min(cues.length - 1, selectedIndex + 10);
      onSelectIndex(next);
      scrollRowIntoView(next);
    } else if (event.key === "PageUp") {
      event.preventDefault();
      const prev = Math.max(0, selectedIndex - 10);
      onSelectIndex(prev);
      scrollRowIntoView(prev);
    } else if (event.key === "Home") {
      event.preventDefault();
      onSelectIndex(0);
      scrollRowIntoView(0);
    } else if (event.key === "End") {
      event.preventDefault();
      const last = cues.length - 1;
      onSelectIndex(last);
      scrollRowIntoView(last);
    } else if (event.key === "Enter" && !readOnly) {
      event.preventDefault();
      startEditing(selectedIndex);
    }
  }

  const visibleCues = cues.slice(startIndex, endIndex);

  return (
    <div
      ref={containerRef}
      className="virtual-table-viewport"
      data-multi-select={canMultiSelect || undefined}
      role="region"
      aria-label={label}
      tabIndex={0}
      data-testid="virtual-subtitle-viewport"
      onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}
      onKeyDown={handleKeyDown}
    >
      <table className="subtitle-grid" aria-rowcount={cues.length}>
        <thead>
          <tr>
            <th scope="col" className={onToggleMark ? "col-idx-head has-mark" : "col-idx-head"}>#</th>
            <th scope="col">Başlangıç</th>
            <th scope="col">Bitiş</th>
            {!compact && showCpsColumn && (
              <th scope="col" className="col-cps">
                {onToggleCpsColumn ? (
                  <button
                    type="button"
                    className="col-timing-toggle is-open"
                    title="Karakter / saniye (okuma hızı) — gizlemek için tıklayın"
                    onClick={onToggleCpsColumn}
                  >
                    K/s ×
                  </button>
                ) : (
                  <span title="Karakter / saniye (okuma hızı)">K/s</span>
                )}
              </th>
            )}
            {showTimingColumns && (
              <>
                <th scope="col" className="col-extra-time">
                  {onToggleTimingColumns ? (
                    <button
                      type="button"
                      className="col-timing-toggle is-open"
                      title="Altyazının ekranda kalma süresi (saniye) — gizlemek için tıklayın"
                      onClick={onToggleTimingColumns}
                    >
                      Süre ×
                    </button>
                  ) : <span title="Altyazının ekranda kalma süresi (saniye)">Süre</span>}
                </th>
                <th scope="col" className="col-extra-time">
                  {onToggleTimingColumns ? (
                    <button
                      type="button"
                      className="col-timing-toggle is-open"
                      title="Sonraki altyazı ile arasındaki boşluk (milisaniye) — gizlemek için tıklayın"
                      onClick={onToggleTimingColumns}
                    >
                      Ara ×
                    </button>
                  ) : <span title="Sonraki altyazı ile arasındaki boşluk (milisaniye)">Ara</span>}
                </th>
              </>
            )}
            <th scope="col" className="col-text-head">
              <div className="col-text-head-inner">
                <span>Metin</span>
                <span className="col-head-tools">
                  {markedCues && markedCues.size > 0 && onJumpToMarked && (
                    <select
                      className="col-marked-select"
                      aria-label="İncelenecek altyazıya git"
                      value=""
                      onChange={(event) => {
                        if (!event.target.value) return;
                        onJumpToMarked(Number(event.target.value));
                      }}
                    >
                      <option value="">★ İşaretli ({markedCues.size})</option>
                      {cues.map((cue, index) => markedCues.has(cue) && (
                        <option key={index} value={index}>{index + 1} · {cue.text.slice(0, 36)}</option>
                      ))}
                    </select>
                  )}
                  {!compact && onToggleCpsColumn && !showCpsColumn && (
                    <button
                      type="button"
                      className="col-timing-toggle"
                      title="Karakter / saniye (okuma hızı) sütununu göster"
                      onClick={onToggleCpsColumn}
                    >
                      + K/s
                    </button>
                  )}
                  {!compact && onToggleTimingColumns && !showTimingColumns && (
                    <button type="button" className="col-timing-toggle" title="Süre ve Ara (ms) sütunlarını göster" onClick={onToggleTimingColumns}>
                      + Süre / Ara
                    </button>
                  )}
                </span>
              </div>
            </th>
          </tr>
        </thead>
        <tbody>
          {topSpacerPx > 0 && (
            <tr className="virtual-spacer-row" aria-hidden="true">
              <td colSpan={4 + (!compact && showCpsColumn ? 1 : 0) + (showTimingColumns ? 2 : 0)}>
                <svg className="virtual-spacer" width="1" height={topSpacerPx} />
              </td>
            </tr>
          )}
          {visibleCues.map((cue, offset) => {
            const idx = startIndex + offset;
            const durationSec = Math.max(0.001, (cue.end - cue.start) / 1000);
            const cps = (cue.text.replace(/<[^>]+>|\{[^}]+\}/g, "").length / durationSec).toFixed(1);
            const isSelected = multiSelection?.indices.size ? multiSelection.indices.has(idx) : idx === selectedIndex;
            const isEditing = idx === editingIndex;
            return (
              <tr
                key={idx}
                aria-rowindex={idx + 1}
                aria-selected={multiSelection ? multiSelection.indices.has(idx) : isSelected}
                className={`subtitle-row${isSelected ? " subtitle-row-selected" : ""}`}
                onMouseDown={multiSelection ? (event) => {
                  if (event.button !== 0) return;
                  suppressClick.current = false;
                  const base = event.ctrlKey || event.metaKey ? multiSelection.indices : new Set<number>();
                  dragRef.current = { anchor: idx, last: idx, base };
                } : undefined}
                onMouseEnter={multiSelection ? () => extendSelection(idx) : undefined}
                onClick={(event) => {
                  if (isEditing || (!readOnly && event.detail > 1)) return;
                  if (suppressClick.current) {
                    suppressClick.current = false;
                    return;
                  }
                  if (multiSelection) {
                    if (event.ctrlKey || event.metaKey) {
                      const next = new Set(multiSelection.indices);
                      if (next.has(idx)) next.delete(idx);
                      else next.add(idx);
                      multiSelection.onChange(next);
                      return;
                    }
                    multiSelection.onChange(new Set([idx]));
                  }
                  onSelectIndex(idx);
                }}
                onDoubleClick={() => startEditing(idx)}
              >
                <td className="col-idx">
                  {onToggleMark ? (
                    <button
                      type="button"
                      className={`row-mark-btn${markedCues?.has(cue) ? " is-marked" : ""}`}
                      aria-label={markedCues?.has(cue) ? `Satır ${idx + 1} işaretini kaldır` : `Satır ${idx + 1} incelenecek olarak işaretle`}
                      title={markedCues?.has(cue) ? "İncelenecek işaretini kaldır" : "İncelenecek olarak işaretle"}
                      onClick={(e) => {
                        e.stopPropagation();
                        onToggleMark(cue);
                      }}
                    >
                      {markedCues?.has(cue) ? "★" : "☆"}
                    </button>
                  ) : (
                    markedCues?.has(cue) && <span title="İncelenecek" aria-label="İncelenecek">★ </span>
                  )}
                  {idx + 1}
                </td>
                <td className="col-time">{formatTimestampMs(cue.start)}</td>
                <td className="col-time">{formatTimestampMs(cue.end)}</td>
                {!compact && showCpsColumn && <td className="col-cps">{cps}</td>}
                {showTimingColumns && <>
                  <td className="col-extra-time">{((cue.end - cue.start) / 1000).toFixed(2)} sn</td>
                  <td className="col-extra-time">{cues[idx + 1] ? cues[idx + 1].start - cue.end : "—"}</td>
                </>}
                <td className="col-text" title={isEditing ? undefined : cue.text}>
                  {isEditing ? (
                    <span className="inline-cue-editor">
                      <textarea
                        rows={draftText.includes("\n") ? 2 : 1}
                        aria-label={`Satır ${idx + 1} metni`}
                        value={draftText}
                        autoFocus
                        onChange={(e) => setDraftText(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && !e.shiftKey) {
                            e.preventDefault();
                            commitEditing();
                          } else if (e.key === "Escape") {
                            e.preventDefault();
                            setEditingIndex(null);
                          }
                        }}
                      />
                      <button type="button" onClick={commitEditing}>
                        Uygula
                      </button>
                      <button
                        type="button"
                        className="inline-cue-cancel"
                        aria-label="İptal"
                        title="Vazgeç (Esc)"
                        onClick={() => setEditingIndex(null)}
                      >
                        ×
                      </button>
                    </span>
                  ) : (
                    <span>{cue.text}</span>
                  )}
                </td>
              </tr>
            );
          })}
          {bottomSpacerPx > 0 && (
            <tr className="virtual-spacer-row" aria-hidden="true">
              <td colSpan={4 + (!compact && showCpsColumn ? 1 : 0) + (showTimingColumns ? 2 : 0)}>
                <svg className="virtual-spacer" width="1" height={bottomSpacerPx} />
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
