import { useEffect, useState } from "react";
import type { SubtitleCue } from "./services/native";
import { formatTimestampMs } from "./VirtualizedSubtitleTable";

interface Props {
  cue?: SubtitleCue;
  cueIndex: number;
  cueCount: number;
  busy: boolean;
  hasVideo: boolean;
  videoPosition: number;
  undoCount: number;
  redoCount: number;
  markedCount?: number;
  onClearMarked?: () => void;
  onUndo: () => void;
  onRedo: () => void;
  onSelect: (index: number) => void;
  onSeek: (ms: number, autoPlay?: boolean) => void;
  onTiming: (start: number, end: number) => void;
  onError: (message: string) => void;
}

function parseTime(value: string): number | undefined {
  const match = /^(\d{1,3}):([0-5]\d):([0-5]\d)[,.](\d{3})$/.exec(value.trim());
  if (!match) return undefined;
  return (+match[1] * 3600 + +match[2] * 60 + +match[3]) * 1000 + +match[4];
}

export default function SyncCuePanel({ cue, cueIndex, cueCount, busy, hasVideo, videoPosition, undoCount, redoCount, markedCount = 0, onClearMarked, onUndo, onRedo, onSelect, onSeek, onTiming, onError }: Props) {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [row, setRow] = useState(String(cueIndex + 1));
  const [wideCueLayout, setWideCueLayout] = useState(
    () => typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(min-width: 1151px)").matches,
  );
  const [videoToolsOpen, setVideoToolsOpen] = useState(false);
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(min-width: 1151px)");
    const sync = () => setWideCueLayout(mq.matches);
    sync();
    mq.addEventListener?.("change", sync);
    return () => mq.removeEventListener?.("change", sync);
  }, []);
  useEffect(() => {
    setStart(cue ? formatTimestampMs(cue.start) : "");
    setEnd(cue ? formatTimestampMs(cue.end) : "");
    setRow(String(cueIndex + 1));
  }, [cueIndex, cue?.start, cue?.end]);

  function commit(nextStart: number | undefined, nextEnd: number | undefined) {
    if (nextStart === undefined || nextEnd === undefined || !Number.isSafeInteger(nextStart) || !Number.isSafeInteger(nextEnd) || nextStart < 0 || nextEnd <= nextStart || nextEnd >= 3_600_000_000) {
      onError("Geçersiz zamanlama: HH:MM:SS,mmm biçimini kullanın. Bitiş, başlangıçtan sonra olmalıdır.");
      return;
    }
    if (cue && (cue.start !== nextStart || cue.end !== nextEnd)) onTiming(nextStart, nextEnd);
  }

  return <section className="sync-card sync-cue-panel" aria-label="Seçili satır senkron araçları">
    <div className="sync-card-head"><h3>Seçili satır · {cue ? `${cueIndex + 1}/${cueCount}` : "Satır yok"}</h3>
      <div className="action-row">
        {markedCount > 1 && onClearMarked && (
          <button type="button" disabled={busy} onClick={onClearMarked} title={`${markedCount} seçili satırı temizle`}>
            Seçimi temizle ({markedCount})
          </button>
        )}
        <button type="button" disabled={busy || undoCount === 0} onClick={onUndo}>Geri al ({undoCount})</button>
        <button type="button" disabled={busy || redoCount === 0} onClick={onRedo}>Yinele ({redoCount})</button>
      </div>
    </div>
    <div className="sync-card-body sync-cue-body">
      <div className="sync-subblock">
        <div className="action-row sync-cue-navigation">
          <button type="button" disabled={busy || cueIndex <= 0 || !cue} onClick={() => onSelect(cueIndex - 1)}>← Önceki</button>
          <form className="action-row" onSubmit={(e) => { e.preventDefault(); const n = Number(row); if (Number.isInteger(n) && n >= 1 && n <= cueCount) onSelect(n - 1); }}>
            <label className="sync-inline-field">Satır <input aria-label="Senkron satır numarası" type="number" min={1} max={cueCount} value={row} onChange={(e) => setRow(e.target.value)} disabled={busy || !cue} required /></label>
            <button type="submit" disabled={busy || !cue}>Git</button>
          </form>
          <button type="button" disabled={busy || cueIndex >= cueCount - 1 || !cue} onClick={() => onSelect(cueIndex + 1)}>Sonraki →</button>
        </div>
        {cue && <><div className="sync-selected-text">{cue.text}</div><span className="sync-empty-hint">Süre: {formatTimestampMs(cue.end - cue.start)}{hasVideo ? ` · Video: ${formatTimestampMs(videoPosition)}` : " · Video seçilmedi"}</span></>}
      </div>
      <div className="sync-subblock">
        <form className="sync-cue-fields" onSubmit={(e) => { e.preventDefault(); commit(parseTime(start), parseTime(end)); }}>
          <label>Başlangıç<input aria-label="Senkron başlangıç zamanı" value={start} onChange={(e) => setStart(e.target.value)} disabled={busy || !cue} required /></label>
          <label>Bitiş<input aria-label="Senkron bitiş zamanı" value={end} onChange={(e) => setEnd(e.target.value)} disabled={busy || !cue} required /></label>
          <button className="release-primary" type="submit" disabled={busy || !cue} aria-label="Bu satırı güncelle" title="Bu satırı güncelle">Güncelle</button>
        </form>
        <div className="sync-cue-actions-wrap">
          <div className="action-row sync-cue-capture">
            <button type="button" disabled={busy || !cue || !hasVideo} onClick={() => setStart(formatTimestampMs(videoPosition))} aria-label="Videodan başlangıç al" title="Videodan başlangıç al">Başlangıcı al</button>
            <button type="button" disabled={busy || !cue || !hasVideo} onClick={() => setEnd(formatTimestampMs(videoPosition))} aria-label="Videodan bitiş al" title="Videodan bitiş al">Bitişi al</button>
            <button type="button" disabled={busy || !cue || !hasVideo} onClick={() => cue && commit(videoPosition, videoPosition + cue.end - cue.start)} aria-label="Satırı video konumuna taşı" title="Satırı video konumuna taşı">Buraya taşı</button>
          </div>
          <details
            className="sync-cue-video-tools"
            open={wideCueLayout || videoToolsOpen}
            onToggle={(e) => { if (!wideCueLayout) setVideoToolsOpen(e.currentTarget.open); }}
          >
            <summary>Videoda satırı dinle</summary>
            <div className="action-row">
              <button type="button" disabled={busy || !cue || !hasVideo} onClick={() => cue && onSeek(cue.start)}>Başlangıca git</button>
              <button type="button" disabled={busy || !cue || !hasVideo} onClick={() => cue && onSeek(cue.end)}>Bitişe git</button>
              <button type="button" disabled={busy || !cue || !hasVideo} onClick={() => cue && onSeek(Math.max(0, cue.start - 1500), true)}>Öncesiyle dinle</button>
            </div>
          </details>
        </div>
      </div>
    </div>
  </section>;
}
