import { useEffect, useRef, useState } from "react";
import type { SubtitleCue, WaveformSummaryDto } from "./services/native";
import { formatTimestampMs } from "./VirtualizedSubtitleTable";

export default function SubtitleWaveform({ waveform, position, onPosition, cue }: {
  waveform: WaveformSummaryDto;
  position: number;
  onPosition: (position: number) => void;
  cue?: SubtitleCue;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [zoom, setZoom] = useState(1);
  const [viewStart, setViewStart] = useState(0);
  const duration = Math.max(1, waveform.durationMs);
  const span = Math.max(1, Math.min(duration, Math.round(duration / zoom)));
  const maxStart = duration - span;
  const start = Math.min(viewStart, maxStart);
  const end = start + span;
  function centerAt(ms: number, nextSpan = span) {
    setViewStart(Math.max(0, Math.min(duration - nextSpan, Math.round(ms - nextSpan / 2))));
  }
  useEffect(() => { setZoom(1); setViewStart(0); }, [waveform]);
  useEffect(() => {
    if (position < start || position > end) centerAt(position);
  }, [position, span, duration]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;
    const { width, height } = canvas;
    const xAt = (ms: number) => (ms - start) / span * width;
    context.clearRect(0, 0, width, height);
    if (cue && cue.end >= start && cue.start <= end) {
      context.fillStyle = "rgba(45, 167, 151, 0.25)";
      const left = Math.max(0, xAt(cue.start));
      const right = Math.min(width, xAt(cue.end));
      context.fillRect(left, 0, Math.max(0, right - left), height);
    }
    const extent = height / 2 - 4;
    context.strokeStyle = "#459caf";
    context.beginPath();
    const peakCount = waveform.peaks.length;
    // Aggregate bins at wide zoom levels so short peaks aren't lost by sampling.
    for (let x = 0; x < width; x++) {
      const first = Math.min(peakCount - 1, Math.floor((start + x / width * span) / duration * peakCount));
      const last = Math.min(peakCount, Math.max(first + 1, Math.ceil((start + (x + 1) / width * span) / duration * peakCount)));
      let peak = 0;
      for (let i = Math.max(0, first); i < last; i++) peak = Math.max(peak, waveform.peaks[i] ?? 0);
      const amplitude = Math.max(1, Math.min(1, peak) * extent);
      context.moveTo(x, height / 2 - amplitude);
      context.lineTo(x, height / 2 + amplitude);
    }
    context.stroke();
    if (position >= start && position <= end) {
      const marker = Math.min(width - 1, xAt(position));
      context.strokeStyle = "#ed9939";
      context.lineWidth = 2;
      context.beginPath(); context.moveTo(marker, 0); context.lineTo(marker, height); context.stroke();
      context.lineWidth = 1;
    }
  }, [waveform, position, cue?.start, cue?.end, start, end, span, duration]);

  return <div className="subtitle-waveform sync-waveform">
    <div className="action-row">
      <label>Yakınlaştır <select aria-label="Dalga formu yakınlaştırma" value={zoom} onChange={(e) => {
        const next = Number(e.target.value); setZoom(next); centerAt(position, Math.max(1, Math.round(duration / next)));
      }}>{[1, 2, 5, 10, 25, 50, 100, 250].map((v) => <option key={v} value={v}>{v}×</option>)}</select></label>
      <button type="button" disabled={!cue} onClick={() => cue && centerAt(Math.min(duration, cue.start))}>Seçili satırı göster</button>
      <button type="button" onClick={() => centerAt(position)}>İşaretçiyi ortala</button>
    </div>
    {zoom > 1 && <label>Görünüm başlangıcı <input type="range" aria-label="Dalga formu görünüm başlangıcı" min={0} max={maxStart} step={1} value={start} onChange={(e) => setViewStart(e.currentTarget.valueAsNumber)} /></label>}
    <canvas ref={canvasRef} width={800} height={110} aria-hidden="true" onClick={(event) => {
      const rect = event.currentTarget.getBoundingClientRect();
      if (rect.width <= 0) return;
      const fraction = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
      onPosition(Math.min(duration, Math.round(start + fraction * span)));
    }} />
    <div className="sync-waveform-times"><span>{formatTimestampMs(start)}</span><span>{formatTimestampMs(end)}</span></div>
    <label>Dalga formu konumu<input type="range" min={0} max={duration} step={1} value={Math.min(duration, position)} onChange={(e) => onPosition(e.currentTarget.valueAsNumber)} aria-valuetext={formatTimestampMs(position)} /></label>
    <div className="action-row">{[-100, -10, 10, 100].map((delta) => <button key={delta} type="button" aria-label={`Dalga formu ${delta > 0 ? "+" : ""}${delta} ms`} onClick={() => onPosition(Math.max(0, Math.min(duration, position + delta)))}>{delta > 0 ? "+" : ""}{delta} ms</button>)}<output>{formatTimestampMs(position)} / {formatTimestampMs(duration)}</output></div>
    <small className="sync-empty-hint">Turkuaz alan seçili altyazı süresi, turuncu çizgi işaretçidir. Dalga çözünürlüğü çıkarılan örneklere bağlıdır.</small>
  </div>;
}
