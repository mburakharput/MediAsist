import { AuditProfiles } from "./SubtitleStudioTools";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Check, Eye, Settings2, X } from "lucide-react";
import { formatTimestampMs } from "./VirtualizedSubtitleTable";
import type { SubtitleCue } from "./services/native";
import {
  applyAuditFixesToCues,
  auditTextPreview,
  isWhitespaceFinding,
  type AuditCategory,
  type AuditItem,
  type AuditThresholds,
} from "./subtitleAudit";

const PAGE_SIZE = 40;

type AuditFilter = "all" | "auto" | AuditCategory;

const CATEGORIES: { key: AuditFilter; label: string }[] = [
  { key: "all", label: "Tümü" },
  { key: "auto", label: "Otomatik Düzeltme" },
  { key: "timing", label: "Zamanlama" },
  { key: "read", label: "Okuma & Satır" },
  { key: "hi", label: "İşitme Engelli & İmza" },
  { key: "format", label: "Biçim & Noktalama" },
  { key: "spell", label: "Yazım & İmla" },
];

interface DualAuditTargets {
  primaryLabel: string;
  secondaryLabel: string;
  active: "primary" | "secondary";
  onChange: (target: "primary" | "secondary") => void;
}

interface Props {
  items: AuditItem[];
  cues: SubtitleCue[];
  previewOpen: boolean;
  onPreviewOpenChange: (open: boolean) => void;
  thresholds: AuditThresholds;
  busy: boolean;
  dualTargets?: DualAuditTargets;
  onChangeThresholds: (next: AuditThresholds) => void;
  onJumpToRow: (cueIndex: number) => void;
  onApplyFixes: (items: AuditItem[]) => void;
  onClose: () => void;
}

export default function SubtitleAuditPanel({
  items,
  cues,
  previewOpen,
  onPreviewOpenChange,
  thresholds,
  busy,
  dualTargets,
  onChangeThresholds,
  onJumpToRow,
  onApplyFixes,
  onClose,
}: Props) {
  const [activeCat, setActiveCat] = useState<AuditFilter>("all");
  const [includeOptional, setIncludeOptional] = useState(false);
  const [excludedPreviewIds, setExcludedPreviewIds] = useState<Set<string>>(() => new Set());
  const previewDialog = useRef<HTMLDialogElement>(null);
  const [reviewItems, setReviewItems] = useState<AuditItem[]>();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [listHeight, setListHeight] = useState<number | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const [page, setPage] = useState(0);
  const [uncheckedIds, setUncheckedIds] = useState<Set<string>>(() => new Set());
  const [checkedManualIds, setCheckedManualIds] = useState<Set<string>>(() => new Set());

  const counts = useMemo(() => {
    const map: Record<AuditFilter, number> = {
      all: items.length,
      auto: 0,
      timing: 0,
      read: 0,
      hi: 0,
      format: 0,
      spell: 0,
    };
    for (const it of items) {
      map[it.cat] += 1;
      if (it.auto && it.fix) map.auto += 1;
    }
    return map;
  }, [items]);

  const visible = useMemo(
    () => {
      if (activeCat === "all") return items;
      if (activeCat === "auto") return items.filter((item) => item.auto && item.fix);
      return items.filter((item) => item.cat === activeCat);
    },
    [items, activeCat],
  );

  const isSelected = (item: AuditItem) =>
    Boolean(item.fix) && (item.auto ? !uncheckedIds.has(item.id) : checkedManualIds.has(item.id));

  const selectedVisible = useMemo(
    () => visible.filter((it) => isSelected(it)),
    [visible, uncheckedIds, checkedManualIds],
  );

  const previewItemsByCue = new Map<number, AuditItem[]>();
  if (previewOpen) {
    for (const item of items) {
      if (!item.fix || !(includeOptional || isSelected(item)) || !cues[item.cueIndex]) continue;
      const rowItems = previewItemsByCue.get(item.cueIndex) ?? [];
      rowItems.push(item);
      previewItemsByCue.set(item.cueIndex, rowItems);
    }
  }
  const batchItems = Array.from(previewItemsByCue.values()).flat()
    .filter((item) => !excludedPreviewIds.has(item.id));
  const batchPreview = previewOpen ? applyAuditFixesToCues(cues, batchItems) : undefined;
  const changesByCue = new Map(batchPreview?.changes.map((change) => [change.cueIndex, change]));

  function closePreview() {
    setReviewItems(undefined);
    onPreviewOpenChange(false);
  }

  useEffect(() => {
    if (!previewOpen || !previewDialog.current) return;
    const dialog = previewDialog.current;
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }, [previewOpen, reviewItems]);

  const maxPage = Math.max(0, Math.ceil(visible.length / PAGE_SIZE) - 1);
  const safePage = Math.min(page, maxPage);
  const start = safePage * PAGE_SIZE;
  const pageItems = visible.slice(start, start + PAGE_SIZE);

  function toggleItem(item: AuditItem) {
    if (!item.fix) return;
    if (item.auto) {
      setUncheckedIds((prev) => {
        const next = new Set(prev);
        if (next.has(item.id)) next.delete(item.id);
        else next.add(item.id);
        return next;
      });
    } else {
      setCheckedManualIds((prev) => {
        const next = new Set(prev);
        if (next.has(item.id)) next.delete(item.id);
        else next.add(item.id);
        return next;
      });
    }
  }

  return (
    <section className="audit-panel" aria-label="Altyazı denetim ve hatalar">
      <div className="audit-head">
        <div className="audit-title">
          <h3>Denetim &amp; Hatalar</h3>
          <span className="naming-count-pill" role="status">
            {items.length === 0
              ? "Hata bulunamadı"
              : `${items.length} bulgu · ${counts.auto} otomatik düzeltilebilir`}
          </span>
        </div>
        <div className="action-row audit-head-actions">
          {selectedVisible.length > 0 && (
            <button
              type="button"
              className="release-primary"
              disabled={busy}
              onClick={() => {
                setReviewItems(selectedVisible);
                onPreviewOpenChange(true);
              }}
            >
              <Check size={13} aria-hidden="true" /> Seçilileri Düzelt ({selectedVisible.length})
            </button>
          )}
          <button
            type="button"
            disabled={busy || !items.some((item) => item.fix)}
            aria-label="Toplu Düzeltme Önizlemesi"
            title="Toplu Düzeltme Önizlemesi"
            aria-haspopup="dialog"
            onClick={() => {
              setIncludeOptional(false);
              setExcludedPreviewIds(new Set());
              setReviewItems(undefined);
              onPreviewOpenChange(true);
            }}
          >
            <Eye size={13} aria-hidden="true" /> <span className="audit-label-full">Toplu Düzeltme Önizlemesi</span><span className="audit-label-short">Önizleme</span>
          </button>
          <button
            type="button"
            disabled={busy}
            aria-expanded={settingsOpen}
            onClick={() => setSettingsOpen((v) => !v)}
          >
            <Settings2 size={13} aria-hidden="true" /> Eşik Ayarları
          </button>
          {visible.length > PAGE_SIZE && (
            <span className="audit-pager">
              <button
                type="button"
                className="audit-page-btn"
                aria-label="Önceki bulgular"
                title="Önceki bulgular"
                disabled={safePage === 0}
                onClick={() => setPage(safePage - 1)}
              >
                ‹
              </button>
              <span className="naming-count-pill">
                {start + 1}–{Math.min(visible.length, start + PAGE_SIZE)} / {visible.length}
              </span>
              <button
                type="button"
                className="audit-page-btn"
                aria-label="Sonraki bulgular"
                title="Sonraki bulgular"
                disabled={safePage >= maxPage}
                onClick={() => setPage(safePage + 1)}
              >
                ›
              </button>
            </span>
          )}
          <button type="button" className="audit-close-btn" aria-label="Denetim panelini kapat" title="Kapat" onClick={onClose}>
            <X size={13} aria-hidden="true" /> <span className="audit-label-full">Kapat</span>
          </button>
        </div>
      </div>

      {dualTargets && (
        <div className="audit-dual-bar" role="tablist" aria-label="Denetlenen altyazı seçimi">
          <button
            type="button"
            role="tab"
            disabled={busy}
            aria-selected={dualTargets.active === "primary"}
            className={`audit-dual-pill${dualTargets.active === "primary" ? " is-active" : ""}`}
            title={dualTargets.primaryLabel}
            onClick={() => {
              if (dualTargets.active !== "primary") {
                setPage(0);
                setUncheckedIds(new Set());
                setCheckedManualIds(new Set());
                dualTargets.onChange("primary");
              }
            }}
          >
            1. Altyazı · {dualTargets.primaryLabel}
          </button>
          <button
            type="button"
            role="tab"
            disabled={busy}
            aria-selected={dualTargets.active === "secondary"}
            className={`audit-dual-pill${dualTargets.active === "secondary" ? " is-active" : ""}`}
            title={dualTargets.secondaryLabel}
            onClick={() => {
              if (dualTargets.active !== "secondary") {
                setPage(0);
                setUncheckedIds(new Set());
                setCheckedManualIds(new Set());
                dualTargets.onChange("secondary");
              }
            }}
          >
            2. Altyazı · {dualTargets.secondaryLabel}
          </button>
        </div>
      )}

      {settingsOpen && (
        <div className="audit-settings-strip">
          <label>
            Maks. Okuma Hızı (K/s)
            <input
              type="number"
              min={10}
              max={40}
              value={thresholds.maxCps}
              onChange={(e) => onChangeThresholds({ ...thresholds, maxCps: Math.max(10, Number(e.target.value) || 20) })}
            />
          </label>
          <label>
            Maks. Satır Uzunluğu (krk)
            <input
              type="number"
              min={25}
              max={80}
              value={thresholds.maxLineChars}
              onChange={(e) => onChangeThresholds({ ...thresholds, maxLineChars: Math.max(25, Number(e.target.value) || 42) })}
            />
          </label>
          <label>
            Min. Süre (ms)
            <input
              type="number"
              min={200}
              max={3000}
              step={100}
              value={thresholds.minDurationMs}
              onChange={(e) => onChangeThresholds({ ...thresholds, minDurationMs: Math.max(200, Number(e.target.value) || 700) })}
            />
          </label>
          <label>
            Maks. Süre (ms)
            <input
              type="number"
              min={3000}
              max={20000}
              step={500}
              value={thresholds.maxDurationMs}
              onChange={(e) => onChangeThresholds({ ...thresholds, maxDurationMs: Math.max(3000, Number(e.target.value) || 7000) })}
            />
          </label>
          <label>
            Min. Ara Boşluk (ms)
            <input
              type="number"
              min={0}
              max={500}
              step={10}
              value={thresholds.minGapMs}
              onChange={(e) => onChangeThresholds({ ...thresholds, minGapMs: Math.max(0, Number(e.target.value) || 80) })}
            />
          </label>
        </div>
      )}

      {settingsOpen && <AuditProfiles thresholds={thresholds} onChange={onChangeThresholds} busy={busy} />}

      <div className="audit-cat-bar" role="tablist" aria-label="Hata kategorileri">
        {CATEGORIES.map((cat) => (
          <button
            key={cat.key}
            type="button"
            role="tab"
            aria-selected={activeCat === cat.key}
            className={`audit-cat-pill${activeCat === cat.key ? " is-active" : ""}`}
            onClick={() => {
              setActiveCat(cat.key);
              setPage(0);
            }}
          >
            {cat.label} <span className="audit-cat-count">{counts[cat.key]}</span>
          </button>
        ))}
      </div>

      <div
        ref={listRef}
        className="audit-finding-list"
        style={listHeight !== null ? { height: `${listHeight}px`, maxHeight: `${listHeight}px` } : undefined}
      >
        {pageItems.length === 0 ? (
          <p className="audit-empty-msg">Bu kategoride bekleyen hata bulunamadı.</p>
        ) : (
          pageItems.map((item) => (
            <div key={item.id} className="audit-finding-row">
              <input
                type="checkbox"
                disabled={!item.fix || busy}
                checked={isSelected(item)}
                aria-label={`Satır ${item.cueIndex + 1} düzeltmesini seç`}
                onChange={() => toggleItem(item)}
              />
              <span className={`audit-tag audit-tag-${item.cat}`}>{item.catLabel}</span>
              <div className="audit-time-col">
                <strong>Satır #{item.cueIndex + 1}</strong>
                <span>{item.timeText}</span>
              </div>
              <div className="audit-detail-col">
                <div
                  className={`audit-diff${isWhitespaceFinding(item) ? " audit-whitespace-diff" : ""}`}
                  title={isWhitespaceFinding(item) ? (item.id.startsWith("r-brk-") ? "· boşluk / ⇥ sekme / ↵ satır sonu" : "· boşluk / ⇥ sekme") : undefined}
                >
                  <span className="audit-old" title={item.oldPreview}>{isWhitespaceFinding(item) ? auditTextPreview(item.oldPreview, item.id.startsWith("r-brk-")) : item.oldPreview}</span>
                  <span>→</span>
                  <span className="audit-new" title={item.nextPreview}>{isWhitespaceFinding(item) && item.fix ? auditTextPreview(item.nextPreview, item.id.startsWith("r-brk-")) : item.nextPreview}</span>
                </div>
                <div className="audit-meta-col">
                  <div className="audit-desc" title={item.desc}>{item.desc}</div>
                  {item.evidence && <div className="audit-evidence" title={item.evidence}>{item.evidence}</div>}
                </div>
              </div>
              <div className="audit-row-btns">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onJumpToRow(item.cueIndex)}
                >
                  {item.cueIndex + 1}. satıra git
                </button>
                {item.fix && (
                  <button
                    type="button"
                    className="release-primary"
                    disabled={busy}
                    onClick={() => onApplyFixes([item])}
                  >
                    Düzelt
                  </button>
                )}
              </div>
            </div>
          ))
        )}
      </div>
      <div
        className="studio-vertical-splitter audit-panel-splitter"
        role="separator"
        aria-orientation="horizontal"
        aria-label="Denetim listesi yüksekliğini ayarla"
        title="Sürükleyerek denetim paneli yüksekliğini ayarlayın (çift tık: sıfırla)"
        onDoubleClick={() => setListHeight(null)}
        onMouseDown={(e) => {
          e.preventDefault();
          const el = listRef.current;
          if (!el) return;
          const startY = e.clientY;
          const startH = el.getBoundingClientRect().height;
          const onMove = (ev: MouseEvent) => {
            const next = Math.max(84, Math.min(620, Math.round(startH + (ev.clientY - startY))));
            setListHeight(next);
          };
          const onUp = () => {
            window.removeEventListener("mousemove", onMove);
            window.removeEventListener("mouseup", onUp);
          };
          window.addEventListener("mousemove", onMove);
          window.addEventListener("mouseup", onUp);
        }}
      />
      {previewOpen && reviewItems && (
        <SubtitleFixReview title="Toplu Düzeltme Önizlemesi" cues={cues} items={reviewItems}
          busy={busy} onApplyFixes={onApplyFixes} onClose={closePreview} />
      )}
      {batchPreview && !reviewItems && (
        <dialog ref={previewDialog} className="audit-batch-dialog" aria-labelledby="audit-batch-title"
          onCancel={(event) => { event.preventDefault(); closePreview(); }}>
          <header className="audit-batch-head">
            <div className="audit-batch-title-wrap">
              <Eye size={16} className="audit-batch-head-icon" aria-hidden="true" />
              <h3 id="audit-batch-title">Toplu Düzeltme Önizlemesi</h3>
            </div>
            <button type="button" className="audit-batch-close" aria-label="Önizlemeyi kapat" onClick={closePreview}>
              <X size={15} aria-hidden="true" />
            </button>
          </header>
          <div className="audit-batch-options">
            <label><input type="checkbox" checked={includeOptional} disabled={busy}
              onChange={(event) => setIncludeOptional(event.target.checked)} /> Düzeltme önerisi olan tüm bulguları dahil et</label>
            <span role="status" className="audit-batch-stats">
              <span className="audit-batch-pill is-change">{batchPreview.changes.length} satır değişecek</span>
              <span className="audit-batch-pill is-manual">{items.filter((item) => !item.fix).length} bulgu elle incelenmeli</span>
            </span>
          </div>
          <div className="audit-batch-table">
            {previewItemsByCue.size ? (
              <table>
                <thead><tr><th>Satır ve öneriler</th><th>Özgün</th><th>Düzeltilmiş</th></tr></thead>
                <tbody>{Array.from(previewItemsByCue, ([cueIndex, suggestions]) => {
                  const before = cues[cueIndex];
                  const change = changesByCue.get(cueIndex);
                  const after = change ? change.after : before;
                  return (
                    <tr key={cueIndex}>
                      <th scope="row">
                        <strong className="audit-batch-line-badge">Satır {cueIndex + 1}</strong>
                        {suggestions.map((item) => (
                          <label key={item.id} className="audit-batch-suggestion">
                            <input type="checkbox" checked={!excludedPreviewIds.has(item.id)} disabled={busy}
                              onChange={(event) => {
                                const checked = event.target.checked;
                                setExcludedPreviewIds((previous) => {
                                  const next = new Set(previous);
                                  if (checked) next.delete(item.id);
                                  else next.add(item.id);
                                  return next;
                                });
                              }} />
                            <span>{item.desc}</span>
                          </label>
                        ))}
                      </th>
                      <td>
                        <time>{formatTimestampMs(before.start)} – {formatTimestampMs(before.end)}</time>
                        <div className="audit-batch-cell-text">{suggestions.some(isWhitespaceFinding) ? auditTextPreview(before.text) : before.text || "(Boş satır)"}</div>
                      </td>
                      <td>{after ? <>
                        <time>{formatTimestampMs(after.start)} – {formatTimestampMs(after.end)}</time>
                        <div className="audit-batch-cell-text">{suggestions.some(isWhitespaceFinding) ? auditTextPreview(after.text) : after.text || "(Boş satır)"}</div>
                        {!change && <span className="audit-batch-unchanged">Değişiklik yok</span>}
                      </> : <span className="audit-batch-delete-badge">Satır silinecek</span>}</td>
                    </tr>
                  );
                })}</tbody>
              </table>
            ) : <p className="audit-batch-empty">Önizlenecek düzeltme önerisi yok.</p>}
          </div>
          <footer className="audit-batch-footer">
            <span className="audit-batch-footer-hint">
              {batchPreview.changes.length > 0 ? `${batchPreview.changes.length} satır incelemeye hazır` : "Uygulanacak değişiklik seçilmedi"}
            </span>
            <div className="audit-batch-footer-actions">
              <button type="button" onClick={closePreview}>Vazgeç</button>
              <button type="button" className="release-primary" disabled={busy || batchPreview.changes.length === 0}
                onClick={() => setReviewItems(batchItems)}>
                <Check size={13} aria-hidden="true" /> Tek Tek İncele
              </button>
            </div>
          </footer>
        </dialog>
      )}
    </section>
  );
}

export function SubtitleFixReview({ title, cues, items, busy, onApplyFixes, onClose }: {
  title: string;
  cues: SubtitleCue[];
  items: AuditItem[];
  busy: boolean;
  onApplyFixes: (items: AuditItem[]) => void;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [index, setIndex] = useState(0);
  const [decisions, setDecisions] = useState<boolean[]>([]);
  const item = items[index];
  const approved = items.filter((_, position) => position < index && decisions[position]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }, []);

  function decide(approve: boolean) {
    const next = [...decisions];
    next[index] = approve;
    setDecisions(next);
    setIndex(index + 1);
  }

  function compareCue(fixes: AuditItem[], cueIndex: number) {
    const change = applyAuditFixesToCues(cues, fixes).changes.find((row) => row.cueIndex === cueIndex);
    return change ? change.after : cues[cueIndex];
  }

  return (
    <dialog ref={dialogRef} className="audit-batch-dialog" aria-labelledby={titleId}
      onCancel={(event) => { event.preventDefault(); onClose(); }}>
      <header className="audit-batch-head">
        <h3 id={titleId}>{title}</h3>
        <button type="button" aria-label="Önizlemeyi kapat" onClick={onClose}><X size={15} aria-hidden="true" /></button>
      </header>
      {item ? <>
        <div className="audit-batch-options" role="status">
          <strong>{index + 1} / {items.length} · Satır {item.cueIndex + 1}</strong>
          <span>{item.desc}{decisions[index] === undefined ? ""
            : decisions[index] ? " · Önceki karar: Onaylandı" : " · Önceki karar: Atlandı"}</span>
        </div>
        <div className="audit-batch-table">
          <table className="audit-review-table">
            <thead><tr><th>Önce</th><th>Bu öneriden sonra</th></tr></thead>
            <tbody><tr>{[compareCue(approved, item.cueIndex), compareCue([...approved, item], item.cueIndex)].map((cue, column) => (
              <td key={column}>{cue ? <>
                <time>{formatTimestampMs(cue.start)} – {formatTimestampMs(cue.end)}</time>
                <div>{isWhitespaceFinding(item) ? auditTextPreview(cue.text) : cue.text || "(Boş satır)"}</div>
              </> : <strong>{column === 0 ? "Satır silinmek üzere işaretlendi" : "Satır silinecek"}</strong>}
                {item.fix?.kind === "replaceBlock" && (column === 0
                  ? cues.slice(item.cueIndex + 1, item.cueIndex + (item.fix.removeCount ?? 1))
                  : item.fix.replacementCues?.slice(1))?.map((extra, extraIndex) =>
                    <div key={extraIndex}><time>{formatTimestampMs(extra.start)} – {formatTimestampMs(extra.end)}</time>{extra.text}</div>)}
              </td>
            ))}</tr></tbody>
          </table>
        </div>
      </> : (
        <div className="audit-batch-options" role="status">
          {approved.length} öneri onaylandı · {items.length - approved.length} öneri atlandı
        </div>
      )}
      <footer className="audit-batch-footer">
        <button type="button" onClick={onClose}>Vazgeç</button>
        <button type="button" disabled={busy || index === 0} onClick={() => setIndex(index - 1)}>Geri</button>
        {item ? <>
          <button type="button" disabled={busy} onClick={() => decide(false)}>Atla</button>
          <button type="button" className="release-primary" disabled={busy} onClick={() => decide(true)}>
            <Check size={13} aria-hidden="true" /> Onayla
          </button>
        </> : (
          <button type="button" className="release-primary" disabled={busy || approved.length === 0}
            onClick={() => {
              onApplyFixes(approved);
              onClose();
            }}>Onaylananları Uygula</button>
        )}
      </footer>
    </dialog>
  );
}
