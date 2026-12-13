import { FeedbackNotice } from "./FeedbackNotice";
import { useState } from "react";
import type { SubtitleCue } from "./services/native";
import { formatTimestampMs } from "./VirtualizedSubtitleTable";
import type { AuditThresholds } from "./subtitleAudit";

export function visibleSubtitleText(text: string) {
  return text.replace(/<[^>]*>|\{\\[^}]*\}/g, "");
}

export function smartSubtitleLines(text: string, width = 42): string {
  const lines = text.split("\n");
  if (lines.length > 1 && lines.some((line) => /^\s*[-–—]/.test(visibleSubtitleText(line)))) return text;
  if (lines.every((line) => visibleSubtitleText(line).length <= width)) return text;
  let flat = "";
  let tail = 0;
  for (const tag of text.matchAll(/<[^>]*>|\{\\[^}]*\}/g)) {
    flat += text.slice(tail, tag.index).replace(/\s+/g, " ") + tag[0];
    tail = tag.index + tag[0].length;
  }
  flat = (flat + text.slice(tail).replace(/\s+/g, " ")).trim();
  const tags = [...flat.matchAll(/<[^>]*>|\{\\[^}]*\}/g)];
  let best = flat;
  let bestScore = Math.max(0, visibleSubtitleText(flat).length - width) * 12;
  for (const space of flat.matchAll(/ /g)) {
    if (tags.some((tag) => space.index > tag.index && space.index < tag.index + tag[0].length)) continue;
    const left = flat.slice(0, space.index);
    const right = flat.slice(space.index + 1);
    const a = visibleSubtitleText(left);
    const b = visibleSubtitleText(right);
    if (!a.trim() || !b.trim()) continue;
    const score = (Math.max(0, a.length - width) + Math.max(0, b.length - width)) * 12
      + Math.abs(a.length - b.length) * .25 - (/[.!?…,:;]$/.test(a) ? 6 : 0);
    if (score < bestScore) {
      best = left + "\n" + right;
      bestScore = score;
    }
  }
  return best;
}

export function suggestedDurations(cues: SubtitleCue[], thresholds: AuditThresholds) {
  return cues.map((cue, index) => {
    const letters = visibleSubtitleText(cue.text).replace(/\s+/g, " ").trim().length;
    const wanted = Math.min(thresholds.maxDurationMs, Math.max(thresholds.minDurationMs,
      Math.ceil(letters * 1000 / thresholds.maxCps)));
    const nextStart = cues[index + 1]?.start;
    const available = nextStart === undefined ? Infinity : nextStart - thresholds.minGapMs;
    const end = Math.min(cue.start + wanted, available);
    return end > cue.end ? { ...cue, end } : cue;
  });
}

type SyncPoint = { source: number; target: number };

export function syncWithPoints(cues: SubtitleCue[], points: SyncPoint[]) {
  const sorted = [...points].sort((a, b) => a.source - b.source);
  if (sorted.length < 2 || sorted.some(({ source, target }, index) =>
    !Number.isSafeInteger(source) || !Number.isSafeInteger(target) || source < 0 || target < 0 ||
    (index > 0 && (source <= sorted[index - 1].source || target <= sorted[index - 1].target)))) {
    throw new Error("En az iki farklı nokta girin. Hedef zamanlar kaynak zamanlarla aynı sırada olmalı.");
  }
  function map(time: number) {
    let right = sorted.findIndex((point, index) => index > 0 && point.source >= time);
    if (right < 0) right = sorted.length - 1;
    const previous = sorted[right - 1];
    const next = sorted[right];
    return Math.max(0, Math.round(previous.target + (time - previous.source) *
      (next.target - previous.target) / (next.source - previous.source)));
  }
  return cues.map((cue) => {
    const start = map(cue.start);
    const end = Math.max(start + 1, map(cue.end));
    return { ...cue, start, end };
  });
}

export function MultiPointSync({ cue, videoPosition, hasVideo, busy, onPreview, onError }: {
  cue?: SubtitleCue;
  videoPosition: number;
  hasVideo: boolean;
  busy: boolean;
  onPreview: (points: SyncPoint[]) => void;
  onError: (message: string) => void;
}) {
  const [points, setPoints] = useState<SyncPoint[]>([]);
  return <details className="sync-advanced-details">
    <summary>Çok noktalı senkron</summary>
    <form className="action-row studio-subpanel-pad" onSubmit={(event) => {
      event.preventDefault();
      const fields = new FormData(event.currentTarget);
      const source = Number(fields.get("source"));
      const target = Number(fields.get("target"));
      if (points.some((point) => point.source === source)) {
        onError("Bu kaynak zaman için zaten bir nokta var.");
        return;
      }
      setPoints([...points, { source, target }].sort((a, b) => a.source - b.source));
    }}>
      <label>Altyazı (ms) <input name="source" type="number" min={0} required disabled={busy} /></label>
      <label>Video (ms) <input name="target" type="number" min={0} required disabled={busy} /></label>
      <button disabled={busy}>Nokta ekle</button>
      <button type="button" disabled={busy || !cue || !hasVideo} onClick={() => {
        if (!cue) return;
        setPoints([...points.filter((point) => point.source !== cue.start), { source: cue.start, target: Math.round(videoPosition) }]
          .sort((a, b) => a.source - b.source));
      }}>Seçili satır ve video konumunu ekle</button>
    </form>
    {points.length > 0 && <ul>{points.map(({ source, target }) =>
      <li key={source}>{formatTimestampMs(source)} → {formatTimestampMs(target)}{" "}
        <button type="button" aria-label={`${formatTimestampMs(source)} noktasını kaldır`} onClick={() =>
          setPoints(points.filter((point) => point.source !== source))}>Kaldır</button>
      </li>)}</ul>}
    <button type="button" disabled={busy || points.length < 2} onClick={() => onPreview(points)}>Senkronu önizle</button>
  </details>;
}

const PROFILE_STORAGE = "mediasist.subtitle.auditProfiles";
function readProfiles(): Record<string, AuditThresholds> {
  try {
    const value = JSON.parse(localStorage.getItem(PROFILE_STORAGE) ?? "{}");
    return typeof value === "object" && value && !Array.isArray(value) ? value : {};
  } catch { return {}; }
}

export function AuditProfiles({ thresholds, onChange, busy }: {
  thresholds: AuditThresholds;
  onChange: (thresholds: AuditThresholds) => void;
  busy: boolean;
}) {
  const [profiles, setProfiles] = useState(readProfiles);
  const [selected, setSelected] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  function write(next: Record<string, AuditThresholds>) {
    try {
      localStorage.setItem(PROFILE_STORAGE, JSON.stringify(next));
      setProfiles(next);
      setError("");
    } catch { setError("Denetim profili kaydedilemedi."); }
  }
  return <div className="action-row studio-audit-profiles">
    <label>Denetim profili <select value={selected} disabled={busy} onChange={(event) => {
      const next = event.target.value;
      setSelected(next);
      if (Object.prototype.hasOwnProperty.call(profiles, next)) onChange(profiles[next]);
    }}>
      <option value="">Profil seç</option>
      {Object.keys(profiles).sort().map((key) => <option key={key}>{key}</option>)}
    </select></label>
    <input aria-label="Denetim profili adı" value={name} onChange={(event) => setName(event.target.value)}
      maxLength={48} placeholder="Profil adı" disabled={busy} />
    <button type="button" disabled={busy || !name.trim()} onClick={() => {
      const key = name.trim();
      write({ ...profiles, [key]: thresholds });
      setSelected(key);
      setName("");
    }}>Eşikleri kaydet</button>
    <button type="button" disabled={busy || !selected} onClick={() => {
      const next = { ...profiles };
      delete next[selected];
      write(next);
      setSelected("");
    }}>Profili kaldır</button>
    {error && <FeedbackNotice as="span" role="alert">{error}</FeedbackNotice>}
  </div>;
}
