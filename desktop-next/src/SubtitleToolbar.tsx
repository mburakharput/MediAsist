import { useRef, type MouseEvent } from "react";
import {
  ArrowLeftRight,
  Languages as TranslateLine,
  CheckCircle2,
  Download,
  Languages,
  SlidersHorizontal,
} from "lucide-react";
import type { SubtitleExportFormat } from "./services/native";

function closeMenu(event: MouseEvent<HTMLButtonElement>) {
  event.currentTarget.closest("details")?.removeAttribute("open");
}

interface SubtitleToolbarProps {
  filePicker: boolean;
  busy: boolean;
  undoCount: number;
  redoCount: number;
  translationActive: boolean;
  canDualSave: boolean;
  onUndo: () => void;
  onRedo: () => void;
  onWrap: () => void;
  onOverlapSuggest: () => void;
  onReadingDuration: () => void;
  onSplitCue: () => void;
  onJoinCues: () => void;
  onReferenceTiming: () => void;
  onTranslateSelectedCue: () => void;
  onCompare: () => void;
  onUnifiedAudit: () => void;
  auditCount?: number;
  onOpenTranslationModal?: () => void;
  onTurkishReview: () => void;
  onSeasonAudit: () => void;
  onSaveVersioned: () => void;
  onExport: (format: SubtitleExportFormat) => void;
  onSaveDraft: () => void;
  onOpenSecondColumn: () => void;
  onDualSave: () => void;
  onMenuOpenChange?: (open: boolean) => void;
}

export default function SubtitleToolbar({
  filePicker,
  busy,
  undoCount,
  redoCount,
  translationActive,
  canDualSave,
  onUndo,
  onRedo,
  onWrap,
  onOverlapSuggest,
  onReadingDuration,
  onSplitCue,
  onJoinCues,
  onReferenceTiming,
  onTranslateSelectedCue,
  onCompare,
  onUnifiedAudit,
  auditCount,
  onOpenTranslationModal,
  onTurkishReview,
  onSeasonAudit,
  onSaveVersioned,
  onExport,
  onSaveDraft,
  onOpenSecondColumn,
  onDualSave,
  onMenuOpenChange,
}: SubtitleToolbarProps) {
  const ribbonRef = useRef<HTMLDivElement>(null);
  function syncMenuOpen() {
    const anyOpen = Boolean(ribbonRef.current?.querySelector("details[open]"));
    onMenuOpenChange?.(anyOpen);
  }
  if (!filePicker) {
    return (
      <div className="action-row">
        <button type="button" disabled={busy || undoCount === 0} onClick={onUndo}>
          Geri al ({undoCount})
        </button>
        <button type="button" disabled={busy || redoCount === 0} onClick={onRedo}>
          Yinele ({redoCount})
        </button>
        <span className="studio-ribbon-sep" aria-hidden="true" />
        <button type="button" disabled={busy} onClick={onWrap}>
          Uzun satırları böl (42 karakter)
        </button>
        <button type="button" disabled={busy} onClick={onOverlapSuggest}>
          Çakışma önerisi
        </button>
        <span className="studio-ribbon-sep" aria-hidden="true" />
        <button type="button" disabled={busy} onClick={onTurkishReview}>
          Türkçe denetle
        </button>
        <button type="button" disabled={busy} onClick={onSeasonAudit}>
          Sezonu denetle
        </button>
        <span className="studio-ribbon-sep" aria-hidden="true" />
        <button type="button" disabled={busy} onClick={onSaveVersioned}>
          Sürümlü SRT kaydet
        </button>
        <button type="button" disabled={busy} onClick={() => onExport("vtt")}>
          WebVTT dışa aktar
        </button>
        <button type="button" disabled={busy} onClick={() => onExport("ass")}>
          ASS dışa aktar
        </button>
        {canDualSave && (
          <button type="button" disabled={busy} onClick={onDualSave}>
            İki SRT dosyasını kaydet
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="studio-flat-ribbon" ref={ribbonRef}>
      <button
        type="button"
        className={auditCount !== undefined ? "studio-audit-btn is-open" : "studio-audit-btn"}
        aria-label="Denetim ve hatalar"
        title="Zamanlama, okuma hızı, işitme engelli (HI), biçim ve Türkçe TDK yazım hatalarını tek panelde denetle"
        disabled={busy}
        onClick={onUnifiedAudit}
      >
        <CheckCircle2 size={13} aria-hidden="true" /> <span className="studio-ribbon-label">Denetim &amp; Hatalar</span>
        {auditCount !== undefined && <span className="studio-audit-badge">{auditCount}</span>}
      </button>
      {onOpenTranslationModal && (
        <button
          type="button"
          className="studio-translate-btn"
          aria-label="Altyazı Çeviri (AI)"
          title="Gemini, DeepL veya Azure ile altyazıyı çevir"
          disabled={busy}
          onClick={onOpenTranslationModal}
        >
          <Languages size={14} aria-hidden="true" /> <span className="studio-ribbon-label">Altyazı Çeviri (AI)</span>
        </button>
      )}
      {translationActive && (
        <button type="button" disabled={busy} onClick={onTranslateSelectedCue}
          aria-label="Seçili satırı çevir" title="Seçili satırı çevir">
          <TranslateLine size={13} aria-hidden="true" /> <span className="studio-ribbon-label">Seçili satırı çevir</span>
        </button>
      )}
      <span className="studio-ribbon-sep" aria-hidden="true" />
      <details className="mkv-tools-menu studio-ribbon-menu" onToggle={syncMenuOpen}>
        <summary title="Düzelt" aria-label="Düzelt"><SlidersHorizontal size={13} aria-hidden="true" /> <span className="studio-ribbon-label">Düzelt ▾</span></summary>
        <div className="mkv-tools-popover studio-ribbon-popover">
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onWrap(); }}>
            Uzun satırları böl (42 karakter)
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onOverlapSuggest(); }}>
            Çakışma önerisi
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onReadingDuration(); }}>
            Okuma süresi öner
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onSplitCue(); }}>
            Seçili altyazıyı ikiye ayır
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onJoinCues(); }}>
            Seçili altyazıyı sonrakine birleştir
          </button>
        </div>
      </details>
      <details className="mkv-tools-menu studio-ribbon-menu" onToggle={syncMenuOpen}>
        <summary title="Karşılaştır" aria-label="Karşılaştır"><ArrowLeftRight size={13} aria-hidden="true" /> <span className="studio-ribbon-label">Karşılaştır ▾</span></summary>
        <div className="mkv-tools-popover studio-ribbon-popover">
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onCompare(); }}>
            Referans altyazıyla karşılaştır
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onReferenceTiming(); }}>
            Referanstan zaman al
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onOpenSecondColumn(); }}>
            İkinci altyazıyı düzenle
          </button>
        </div>
      </details>
      {canDualSave && (
        <button type="button" className="release-primary" disabled={busy} onClick={onDualSave}>
          İki SRT dosyasını kaydet
        </button>
      )}
      <details className="mkv-tools-menu studio-ribbon-menu studio-ribbon-export" onToggle={syncMenuOpen}>
        <summary title="Dışa Aktar" aria-label="Dışa Aktar"><Download size={13} aria-hidden="true" /> <span className="studio-ribbon-label">Dışa Aktar ▾</span></summary>
        <div className="mkv-tools-popover studio-ribbon-popover studio-ribbon-popover-right">
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onExport("srt"); }}>
            SubRip (.srt)
          </button>
          <button type="button" aria-label="WebVTT dışa aktar" disabled={busy} onClick={(e) => { closeMenu(e); onExport("vtt"); }}>
            WebVTT dışa aktar (.vtt)
          </button>
          <button type="button" aria-label="ASS dışa aktar" disabled={busy} onClick={(e) => { closeMenu(e); onExport("ass"); }}>
            ASS dışa aktar (.ass)
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onExport("ssa"); }}>
            SubStation Alpha (.ssa)
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onExport("sub"); }}>
            MicroDVD (.sub)
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onExport("sbv"); }}>
            YouTube SubViewer (.sbv)
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onExport("lrc"); }}>
            Senkronize Metin (.lrc)
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onExport("ttml"); }}>
            Timed Text XML (.ttml)
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onExport("txt"); }}>
            Düz Metin (.txt)
          </button>
          <button type="button" disabled={busy} onClick={(e) => { closeMenu(e); onSaveDraft(); }}>
            Taslak kaydet (.inceleme.json)
          </button>
        </div>
      </details>
    </div>
  );
}
