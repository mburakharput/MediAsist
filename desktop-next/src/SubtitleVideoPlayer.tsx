import { FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Film, Pause, Play, LocateFixed, Repeat, Volume2, VolumeX, Rewind, FastForward, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, StepBack, StepForward, X } from "lucide-react";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { formatTimestampMs } from "./VirtualizedSubtitleTable";
import {
  nativeVideoClose,
  nativeVideoGetStatus,
  nativeVideoOpen,
  nativeVideoSeek,
  nativeVideoSetBounds,
  nativeVideoSetPause,
  nativeVideoSetRate,
  nativeVideoSetVolume,
  nativeVideoSetAudioTrack,
  nativeVideoUpdateSubtitles,
  type StudioVideoPreviewDto,
  type SubtitleCue,
} from "./services/native";

interface Props {
  video?: StudioVideoPreviewDto;
  cues: SubtitleCue[];
  selectedIndex: number;
  previewSize: string;
  previewContrast: boolean;
  busy: boolean;
  overlayVisible?: boolean;
  onAudioTrackChange?: (ordinal: number | undefined) => void;
  onAudioTrackError?: (message: string) => void;
  seekRequest?: { seq: number; ms: number; autoPlay?: boolean };
  active?: boolean;
  syncMode?: boolean;
  compactControls?: boolean;
  showFineSeek?: boolean;
  fps?: string;
  onPositionChange?: (ms: number) => void;
  onPickVideo: () => void;
  onCloseVideo?: () => void;
  onSelectCueIndex: (index: number) => void;
  onFallbackTranscode?: (token: string) => void;
  onSeekWindow?: (token: string, startMs: number) => void;
}

const SPEED_OPTIONS = [0.5, 0.75, 1, 1.25, 1.5, 2] as const;

function mapSafeSubtitleColor(raw: string): string {
  const clean = raw.trim().toLowerCase();
  if (clean === "yellow" || clean === "#ffff00" || clean === "#ff0") return "yellow";
  if (clean === "cyan" || clean === "aqua" || clean === "#00ffff" || clean === "#0ff") return "cyan";
  if (clean === "lime" || clean === "green" || clean === "#00ff00" || clean === "#0f0") return "green";
  if (clean === "red" || clean === "#ff0000" || clean === "#f00") return "red";
  if (clean === "orange" || clean === "#ffa500") return "orange";
  if (clean === "magenta" || clean === "fuchsia" || clean === "#ff00ff") return "magenta";
  return "white";
}

export function extractCueAlignmentAndBody(rawText: string): { align: number; cleaned: string } {
  const anMatch = rawText.match(/\{\\an([1-9])\}/i);
  const align = anMatch ? Number(anMatch[1]) : 2;
  const cleaned = rawText.replace(/\{[^}]*\}/g, "").replace(/\r\n/g, "\n");
  return { align, cleaned };
}

/**
 * Safely renders SRT inline formatting (`<i>`, `<b>`, `<u>`, `<s>`, `<br>`, `<font color>`)
 * into React nodes without `dangerouslySetInnerHTML` or inline `style` attributes (CSP-clean).
 */
export function renderFormattedSubtitleNodes(cleaned: string): ReactNode[] {
  const tokenRe = /(<\/?(?:i|b|u|s|font)(?:\s+[^>]*)?>|<br\s*\/?>|\n)/gi;
  const parts = cleaned.split(tokenRe);
  interface StyleState {
    bold: boolean;
    italic: boolean;
    underline: boolean;
    strike: boolean;
    color: string;
  }
  const state: StyleState = {
    bold: false,
    italic: false,
    underline: false,
    strike: false,
    color: "white",
  };
  const colorStack: string[] = [];
  const out: ReactNode[] = [];

  parts.forEach((part, idx) => {
    if (!part) return;
    if (part === "\n" || /^<br\s*\/?>$/i.test(part)) {
      out.push(<br key={`br-${idx}`} />);
      return;
    }
    if (part.startsWith("<") && part.endsWith(">")) {
      const lower = part.toLowerCase();
      if (lower === "<i>") state.italic = true;
      else if (lower === "</i>") state.italic = false;
      else if (lower === "<b>") state.bold = true;
      else if (lower === "</b>") state.bold = false;
      else if (lower === "<u>") state.underline = true;
      else if (lower === "</u>") state.underline = false;
      else if (lower === "<s>") state.strike = true;
      else if (lower === "</s>") state.strike = false;
      else if (lower.startsWith("<font")) {
        colorStack.push(state.color);
        const colorAttr = part.match(/color\s*=\s*["']?([^"'\s>]+)/i);
        if (colorAttr?.[1]) {
          state.color = mapSafeSubtitleColor(colorAttr[1]);
        }
      } else if (lower === "</font>") {
        state.color = colorStack.pop() ?? "white";
      }
      return;
    }

    let node: ReactNode = part;
    if (state.bold) node = <strong key={`b-${idx}`}>{node}</strong>;
    if (state.italic) node = <em key={`i-${idx}`}>{node}</em>;
    if (state.underline) node = <u key={`u-${idx}`}>{node}</u>;
    if (state.strike) node = <s key={`s-${idx}`}>{node}</s>;
    out.push(
      <span key={`t-${idx}`} className="sub-render-span" data-sub-color={state.color}>
        {node}
      </span>,
    );
  });

  return out;
}

export default function SubtitleVideoPlayer({
  video,
  cues,
  selectedIndex,
  previewSize,
  previewContrast,
  busy,
  overlayVisible = true,
  active = true,
  syncMode = false,
  compactControls = false,
  showFineSeek = syncMode,
  fps,
  onPositionChange,
  seekRequest,
  onAudioTrackChange,
  onAudioTrackError,
  onPickVideo,
  onCloseVideo,
  onSelectCueIndex,
  onFallbackTranscode,
  onSeekWindow,
}: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const fallbackRequestedForRef = useRef<string | null>(null);
  const lastSeekSeqRef = useRef<number>(0);
  const autoPlayOnLoadRef = useRef<boolean>(false);
  const pendingTargetMsRef = useRef<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [volume, setVolume] = useState(100);
  const [muted, setMuted] = useState(false);
  const [wideVideoLayout, setWideVideoLayout] = useState(() => window.matchMedia?.("(min-width: 1151px)").matches ?? false);
  const [timeToolsOpen, setTimeToolsOpen] = useState(false);

  useEffect(() => {
    const query = window.matchMedia?.("(min-width: 1151px)");
    if (!query) return;
    const update = () => setWideVideoLayout(query.matches);
    query.addEventListener("change", update);
    update();
    return () => query.removeEventListener("change", update);
  }, []);
  const [tooltip, setTooltip] = useState<{ text: string; x: number; y: number }>();

  function showTooltip(target: EventTarget | null) {
    if (!(target instanceof Element)) return;
    if (target.closest(".studio-video-volume")) {
      setTooltip(undefined);
      return;
    }
    const control = target.closest("button, select, input[aria-label], summary");
    if (!control) return;
    const text = control.getAttribute("data-video-tip") || control.getAttribute("aria-label") || control.textContent?.trim();
    if (!text) return;
    const rect = control.getBoundingClientRect();
    const inHeader = Boolean(control.closest(".studio-video-header"));
    setTooltip({
      text,
      x: rect.left + rect.width / 2,
      y: inHeader ? Math.max(8, rect.top - 30) : rect.bottom + 6,
    });
  }

  useEffect(() => {
    if (!tooltip) return;
    const hideTooltip = () => setTooltip(undefined);
    window.addEventListener("scroll", hideTooltip, true);
    window.addEventListener("resize", hideTooltip);
    return () => {
      window.removeEventListener("scroll", hideTooltip, true);
      window.removeEventListener("resize", hideTooltip);
    };
  }, [tooltip]);
  const effectiveVolume = muted ? 0 : volume;
  const volumeRef = useRef(effectiveVolume);
  const [audioTracks, setAudioTracks] = useState<{ id: number; name: string }[]>([]);
  const [audioTrackId, setAudioTrackId] = useState<number>();
  useEffect(() => {
    setAudioTracks([]);
    setAudioTrackId(undefined);
    onAudioTrackChange?.(undefined);
  }, [video?.token, onAudioTrackChange]);
  const useNative = Boolean(video?.nativePlayer && video?.token);
  const clipOffsetMs = video?.clipOffsetMs ?? 0;
  const clipDurationMs = video?.clipDurationMs ?? 0;
  const [currentMs, setCurrentMs] = useState(clipOffsetMs);
  const [durationMs, setDurationMs] = useState(video?.durationMs ?? 0);
  const [speed, setSpeed] = useState<number>(1);
  const [jumpTime, setJumpTime] = useState("");
  const [jumpError, setJumpError] = useState("");
  const [loopCue, setLoopCue] = useState(false);
  const selectedCue = cues[selectedIndex];
  const [fpsNumerator, fpsDenominator = "1"] = (fps || "").split("/");
  const frameRate = Number(fpsNumerator) / Number(fpsDenominator);
  const frameStep = Number.isFinite(frameRate) && frameRate >= 1 && frameRate <= 240 ? 1000 / frameRate : undefined;
  const loopRef = useRef<{ start: number; end: number } | null>(null);
  loopRef.current = loopCue && selectedCue ? selectedCue : null;
  useEffect(() => { onPositionChange?.(currentMs); }, [currentMs, onPositionChange]);

  useEffect(() => {
    setPlaying(false);
    setCurrentMs(video?.clipOffsetMs ?? 0);
    setDurationMs(video?.durationMs ?? 0);
  }, [video?.url, video?.durationMs, video?.clipOffsetMs]);

  useEffect(() => {
    if (!useNative || !video?.token) return;
    let cancelled = false;
    const initialMs = cues[selectedIndex]?.start ?? 0;
    void nativeVideoOpen(video.token, initialMs, false, cues).then(() => {
      if (!cancelled) return nativeVideoSetVolume(volumeRef.current);
    }).catch(() => {});
    return () => {
      cancelled = true;
      void nativeVideoClose().catch(() => {});
    };
  }, [useNative, video?.token]);

  useEffect(() => {
    volumeRef.current = effectiveVolume;
    if (useNative) void nativeVideoSetVolume(effectiveVolume).catch(() => {});
    else if (videoRef.current) videoRef.current.volume = effectiveVolume / 100;
  }, [effectiveVolume, useNative, video?.url]);

  const initialCuesLoadedTokenRef = useRef<string | null>(null);

  useEffect(() => {
    if (!useNative || !video?.token) {
      initialCuesLoadedTokenRef.current = null;
      return;
    }
    if (initialCuesLoadedTokenRef.current !== video.token) {
      initialCuesLoadedTokenRef.current = video.token;
      return;
    }
    const timer = window.setTimeout(() => {
      void nativeVideoUpdateSubtitles(cues).catch(() => {});
    }, 250);
    return () => window.clearTimeout(timer);
  }, [useNative, video?.token, cues]);

  useEffect(() => {
    if (!useNative) return;
    let disposed = false;
    let lastKey = "";

    const syncBounds = async () => {
      if (disposed) return;
      const el = stageRef.current;
      if (!el || !overlayVisible || document.hidden) {
        if (lastKey !== "hidden") {
          lastKey = "hidden";
          await nativeVideoSetBounds(0, 0, 0, 0, false).catch(() => {});
        }
        return;
      }
      const rect = el.getBoundingClientRect();
      let topLimit = 0;
      let bottomLimit = window.innerHeight;
      let leftLimit = 0;
      let rightLimit = window.innerWidth;
      let cur: HTMLElement | null = el.parentElement;
      while (cur) {
        const style = window.getComputedStyle(cur);
        if (/(auto|scroll|hidden)/.test(style.overflowY)) {
          const r = cur.getBoundingClientRect();
          topLimit = Math.max(topLimit, r.top);
          bottomLimit = Math.min(bottomLimit, r.bottom);
        }
        if (/(auto|scroll|hidden)/.test(style.overflowX)) {
          const r = cur.getBoundingClientRect();
          leftLimit = Math.max(leftLimit, r.left);
          rightLimit = Math.min(rightLimit, r.right);
        }
        cur = cur.parentElement;
      }
      const pageHeader = document.querySelector<HTMLElement>(".release-page-header");
      if (pageHeader) {
        topLimit = Math.max(topLimit, pageHeader.getBoundingClientRect().bottom);
      }
      const statusBar = document.querySelector<HTMLElement>(".release-status-bar");
      if (statusBar) {
        bottomLimit = Math.min(bottomLimit, statusBar.getBoundingClientRect().top);
      }
      const visLeft = Math.max(rect.left, leftLimit);
      const visTop = Math.max(rect.top, topLimit);
      const visRight = Math.min(rect.right, rightLimit);
      const visBottom = Math.min(rect.bottom, bottomLimit);
      const visWidth = visRight - visLeft;
      const visHeight = visBottom - visTop;
      const hidden =
        rect.width < 20 ||
        rect.height < 20 ||
        visWidth < 40 ||
        visHeight < 40;
      if (hidden) {
        if (lastKey !== "hidden") {
          lastKey = "hidden";
          await nativeVideoSetBounds(0, 0, 0, 0, false).catch(() => {});
        }
        return;
      }
      const dpr = window.devicePixelRatio || 1;
      const x = Math.round(visLeft * dpr);
      const y = Math.round(visTop * dpr);
      const w = Math.round(visWidth * dpr);
      const h = Math.round(visHeight * dpr);
      const key = `${x},${y},${w},${h},${window.screenX},${window.screenY}`;
      if (key === lastKey) return;
      lastKey = key;
      await nativeVideoSetBounds(x, y, w, h, true).catch(() => {});
    };

    let syncing = false;
    let resyncNeeded = false;
    const scheduleSync = () => {
      if (syncing) {
        resyncNeeded = true;
        return;
      }
      syncing = true;
      void syncBounds().finally(() => {
        syncing = false;
        if (resyncNeeded && !disposed) {
          resyncNeeded = false;
          scheduleSync();
        }
      });
    };
    const handleViewportResize = () => {
      lastKey = "";
      scheduleSync();
      window.requestAnimationFrame(() => {
        if (disposed) return;
        lastKey = "";
        scheduleSync();
      });
      window.setTimeout(() => {
        if (disposed) return;
        lastKey = "";
        scheduleSync();
      }, 160);
      window.setTimeout(() => {
        if (disposed) return;
        lastKey = "";
        scheduleSync();
      }, 380);
    };
    scheduleSync();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(scheduleSync) : null;
    if (ro && stageRef.current) ro.observe(stageRef.current);
    window.addEventListener("resize", handleViewportResize, { passive: true });
    window.addEventListener("scroll", scheduleSync, { capture: true, passive: true });
    document.addEventListener("visibilitychange", scheduleSync);
    const guardTimer = window.setInterval(scheduleSync, 120);

    let unlistenMove: (() => void) | undefined;
    let unlistenResize: (() => void) | undefined;
    let unlistenWheel: (() => void) | undefined;
    try {
      const win = getCurrentWindow();
      void win.onMoved(scheduleSync).then((u) => {
        unlistenMove = u;
      }).catch(() => {});
      void win.onResized(handleViewportResize).then((u) => {
        unlistenResize = u;
      }).catch(() => {});
      void import("@tauri-apps/api/event").then(({ listen }) =>
        listen<number>("mediasist-native-video-wheel", (event) => {
          if (disposed || !active) return;
          const delta = Number(event.payload);
          if (!Number.isFinite(delta) || delta === 0) return;
          const px = Math.round((delta / 120) * 64);
          const col = stageRef.current?.closest<HTMLElement>(".studio-video-column");
          if (col && col.scrollHeight > col.clientHeight + 2) {
            col.scrollTop += px;
            scheduleSync();
            return;
          }
          const work = stageRef.current?.closest<HTMLElement>(".studio-work-scroll");
          if (work && work.scrollHeight > work.clientHeight + 2) {
            work.scrollTop += px;
            scheduleSync();
          }
        }).then((u) => {
          if (disposed) u();
          else unlistenWheel = u;
        }),
      ).catch(() => {});
    } catch {
      // Non-Tauri test environment
    }

    return () => {
      disposed = true;
      window.clearInterval(guardTimer);
      ro?.disconnect();
      window.removeEventListener("resize", handleViewportResize);
      window.removeEventListener("scroll", scheduleSync, { capture: true });
      document.removeEventListener("visibilitychange", scheduleSync);
      unlistenMove?.();
      unlistenResize?.();
      unlistenWheel?.();
      void nativeVideoSetBounds(0, 0, 0, 0, false).catch(() => {});
    };
  }, [useNative, overlayVisible, video?.token]);

  useEffect(() => {
    if (!useNative || !active) return;
    let disposed = false;
    const timer = window.setInterval(() => {
      void nativeVideoGetStatus()
        .then((st) => {
          if (disposed || !st.active) return;
          const tracks = st.audioTracks ?? [];
          setAudioTracks((previous) => previous.length === tracks.length &&
            previous.every((track, index) => track.id === tracks[index].id && track.name === tracks[index].name)
            ? previous : tracks);
          setAudioTrackId(st.audioTrackId ?? undefined);
          const ordinal = tracks.findIndex((track) => track.id === st.audioTrackId);
          onAudioTrackChange?.(ordinal >= 0 ? ordinal : undefined);
          setPlaying(st.playing);
          if (st.durationMs > 0) setDurationMs(st.durationMs);
          setCurrentMs(st.currentMs);
          const loop = loopRef.current;
          if (loop && st.playing && st.currentMs >= loop.end) {
            void nativeVideoSeek(loop.start, true).catch(() => {});
            return;
          }
          if (st.playing && !loop) {
            const hit = cues.findIndex((c) => c.start <= st.currentMs && st.currentMs < c.end);
            if (hit >= 0 && hit !== selectedIndex) {
              onSelectCueIndex(hit);
            }
          }
        })
        .catch(() => {});
    }, 250);
    return () => { disposed = true; window.clearInterval(timer); };
  }, [useNative, active, cues, selectedIndex, onSelectCueIndex, video?.token, onAudioTrackChange]);

  useEffect(() => {
    if (!seekRequest) { lastSeekSeqRef.current = 0; return; }
    if (!video || seekRequest.seq === lastSeekSeqRef.current) return;
    lastSeekSeqRef.current = seekRequest.seq;
    seekToMs(seekRequest.ms, seekRequest.autoPlay ?? true, seekRequest.autoPlay === false);
  }, [seekRequest, video]);

  function triggerFallbackIfAvailable() {
    if (!video?.fallbackAvailable || !video.token || !onFallbackTranscode) return;
    if (fallbackRequestedForRef.current === video.token) return;
    fallbackRequestedForRef.current = video.token;
    onFallbackTranscode(video.token);
  }

  const activeOverlayCues = useMemo(() => {
    if (!video) {
      const sel = cues[selectedIndex];
      return sel ? [sel] : [];
    }
    return cues.filter((c) => c.start <= currentMs && currentMs < c.end);
  }, [cues, currentMs, selectedIndex, video]);

  const primaryOverlay = useMemo(() => {
    if (activeOverlayCues.length === 0) return undefined;
    const joined = activeOverlayCues.map((c) => c.text).join("\n");
    const { align, cleaned } = extractCueAlignmentAndBody(joined);
    return { align, nodes: renderFormattedSubtitleNodes(cleaned) };
  }, [activeOverlayCues]);

  function togglePlay() {
    if (busy) return;
    if (useNative) {
      const nextPaused = playing;
      setPlaying(!nextPaused);
      void nativeVideoSetPause(nextPaused).catch(() => {});
      return;
    }
    const el = videoRef.current;
    if (!el) return;
    if (el.paused) {
      void el.play().catch(() => {});
    } else {
      el.pause();
    }
  }

  function seekToMs(targetMs: number, autoPlay = false, pause = false) {
    const clamped = Math.max(0, durationMs > 0 ? Math.min(targetMs, durationMs) : targetMs);
    setCurrentMs(clamped);
    if (useNative) {
      if (autoPlay) setPlaying(true);
      if (pause) setPlaying(false);
      void (pause ? nativeVideoSetPause(true).then(() => nativeVideoSeek(Math.round(clamped), false)) : nativeVideoSeek(Math.round(clamped), autoPlay)).catch(() => {});
      return;
    }
    const el = videoRef.current;
    if (pause) { el?.pause(); setPlaying(false); autoPlayOnLoadRef.current = false; }
    if (clipDurationMs > 0 && video?.token && onSeekWindow) {
      const inWindow = clamped >= clipOffsetMs && clamped < clipOffsetMs + Math.max(1000, clipDurationMs - 1000);
      if (!inWindow) {
        autoPlayOnLoadRef.current = autoPlay || (!pause && playing);
        pendingTargetMsRef.current = clamped;
        onSeekWindow(video.token, clamped);
        return;
      }
      if (el) {
        el.currentTime = Math.max(0, (clamped - clipOffsetMs) / 1000);
        if (autoPlay) void el.play().catch(() => {});
      }
      return;
    }
    if (el) {
      el.currentTime = clamped / 1000;
      if (autoPlay) void el.play().catch(() => {});
    }
  }

  function handleSpeedChange(nextSpeed: number) {
    setSpeed(nextSpeed);
    if (useNative) {
      void nativeVideoSetRate(nextSpeed).catch(() => {});
      return;
    }
    if (videoRef.current) {
      videoRef.current.playbackRate = nextSpeed;
    }
  }

  function jumpToSelectedCue() {
    const cue = cues[selectedIndex];
    if (!cue) return;
    seekToMs(cue.start, true);
  }

  useEffect(() => {
    if (!video || !active || !overlayVisible || busy) return;
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || tag === "BUTTON" || target?.isContentEditable) {
        return;
      }
      if (event.code === "Space" && !event.ctrlKey && !event.altKey && !event.metaKey) {
        event.preventDefault();
        togglePlay();
      } else if (event.altKey && event.key === "ArrowLeft") {
        event.preventDefault();
        seekToMs(currentMs - 3000);
      } else if (event.altKey && event.key === "ArrowRight") {
        event.preventDefault();
        seekToMs(currentMs + 3000);
      } else if (event.altKey && event.key.toLowerCase() === "g") {
        event.preventDefault();
        jumpToSelectedCue();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  return (
    <section className={`studio-video-card${syncMode ? " studio-video-sync" : ""}`} aria-label="Canlı video ve altyazı önizlemesi"
      onMouseOver={(event) => showTooltip(event.target)}
      onMouseOut={(event) => {
        const source = event.target instanceof Element ? event.target.closest("button, select, input[aria-label], summary") : null;
        if (source && (!(event.relatedTarget instanceof Node) || !source.contains(event.relatedTarget))) setTooltip(undefined);
      }}
      onMouseLeave={() => setTooltip(undefined)}
      onFocus={(event) => showTooltip(event.target)}
      onBlur={() => setTooltip(undefined)}>
      {tooltip && createPortal(<div className="studio-video-tooltip" role="tooltip" style={{ left: tooltip.x, top: tooltip.y }}>{tooltip.text}</div>, document.body)}
      <div className="studio-video-header">
        <div className="studio-video-title-row">
          <Film size={15} />
          <strong title={video?.fileName}>
            {video ? video.fileName : "Canlı Video & Altyazı Önizlemesi"}
          </strong>
        </div>
        <div className="studio-video-header-actions">
          {compactControls && video && (
            <div style={{ display: "inline-flex", alignItems: "center", gap: 3, marginRight: 4 }}>
              <button
                type="button"
                className="studio-video-pick-btn"
                aria-label="5 saniye geri al"
                data-video-tip="5 saniye geri al"
                disabled={busy}
                onClick={() => seekToMs(currentMs - 5000)}
                style={{ width: 26, height: 26, padding: 0, display: "inline-flex", alignItems: "center", justifyContent: "center" }}
              >
                <Rewind size={13} aria-hidden="true" />
              </button>
              <button
                type="button"
                className="studio-video-pick-btn"
                aria-label={playing ? "Duraklat" : "Oynat"}
                data-video-tip={playing ? "Duraklat" : "Oynat"}
                disabled={busy}
                onClick={togglePlay}
                style={{ width: 26, height: 26, padding: 0, display: "inline-flex", alignItems: "center", justifyContent: "center" }}
              >
                {playing ? <Pause size={13} aria-hidden="true" /> : <Play size={13} aria-hidden="true" />}
              </button>
              <button
                type="button"
                className="studio-video-pick-btn"
                aria-label="5 saniye ileri al"
                data-video-tip="5 saniye ileri al"
                disabled={busy}
                onClick={() => seekToMs(currentMs + 5000)}
                style={{ width: 26, height: 26, padding: 0, display: "inline-flex", alignItems: "center", justifyContent: "center" }}
              >
                <FastForward size={13} aria-hidden="true" />
              </button>
              <button
                type="button"
                className="studio-video-pick-btn"
                aria-label={effectiveVolume > 0 ? "Sesi kapat" : "Sesi aç"}
                data-video-tip={effectiveVolume > 0 ? "Sesi kapat" : "Sesi aç"}
                disabled={busy}
                onClick={() => {
                  if (volume === 0) setVolume(100);
                  setMuted(effectiveVolume > 0);
                }}
                style={{ width: 26, height: 26, padding: 0, display: "inline-flex", alignItems: "center", justifyContent: "center" }}
              >
                {effectiveVolume > 0 ? <Volume2 size={13} aria-hidden="true" /> : <VolumeX size={13} aria-hidden="true" />}
              </button>
              <input
                type="range"
                aria-label="Ses düzeyi"
                data-video-tip={`Ses: %${Math.round(effectiveVolume)}`}
                min={0}
                max={100}
                step={1}
                value={effectiveVolume}
                disabled={busy}
                onChange={(e) => {
                  const next = Number(e.target.value);
                  setMuted(next === 0);
                  setVolume(next);
                }}
                style={{ width: 72, height: 14, margin: "0 2px", padding: 0, border: 0, outline: "none", cursor: "pointer", accentColor: "var(--accent-teal, #0d9488)" }}
              />
            </div>
          )}
        <button type="button" className="studio-video-pick-btn" disabled={busy} onClick={onPickVideo} data-video-tip="Önizlenecek video dosyasını seç">
          {video ? "Değiştir" : "Önizleme videosu seç"}
        </button>
          {video && onCloseVideo && (
            <button type="button" className="studio-video-pick-btn" aria-label="Videoyu kapat" disabled={busy} onClick={onCloseVideo}>
              <X size={14} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {video ? (
        <div
          ref={stageRef}
          className="studio-video-stage"
          data-preview-size={previewSize}
          data-preview-contrast={previewContrast ? "high" : "normal"}
          role="button"
          tabIndex={busy ? -1 : 0}
          aria-disabled={busy}
          aria-label={playing ? "Video görüntüsünü duraklat" : "Video görüntüsünü oynat"}
          title="Oynat / duraklat"
          onClick={togglePlay}
          onKeyDown={(event) => {
            if (event.key !== "Enter" && event.key !== " ") return;
            event.preventDefault();
            event.stopPropagation();
            togglePlay();
          }}
        >
          {useNative ? (
            <div className="studio-native-stage-placeholder" aria-label="Gömülü VLC video alanı" />
          ) : (
            <video
              key={video.url}
              ref={videoRef}
              src={video.url}
              className="studio-video-element"
              preload="auto"
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onError={() => triggerFallbackIfAvailable()}
              onCanPlay={(e) => {
                if (pendingTargetMsRef.current !== null) {
                  const target = pendingTargetMsRef.current;
                  pendingTargetMsRef.current = null;
                  e.currentTarget.currentTime = Math.max(0, (target - clipOffsetMs) / 1000);
                  setCurrentMs(target);
                }
                if (autoPlayOnLoadRef.current) {
                  autoPlayOnLoadRef.current = false;
                  void e.currentTarget.play().catch(() => {});
                }
              }}
              onLoadedMetadata={(e) => {
                if (clipDurationMs === 0) {
                  const dur = Math.round(e.currentTarget.duration * 1000);
                  if (Number.isFinite(dur) && dur > 0) setDurationMs(dur);
                }
                e.currentTarget.playbackRate = speed;
                if (e.currentTarget.videoWidth === 0 && video.fallbackAvailable) {
                  triggerFallbackIfAvailable();
                }
              }}
              onEnded={() => {
                if (clipDurationMs > 0 && video.token && onSeekWindow && clipOffsetMs + clipDurationMs < durationMs - 1000) {
                  autoPlayOnLoadRef.current = true;
                  onSeekWindow(video.token, clipOffsetMs + clipDurationMs);
                }
              }}
              onTimeUpdate={(e) => {
                const ms = clipOffsetMs + Math.round(e.currentTarget.currentTime * 1000);
                setCurrentMs(ms);
                const loop = loopRef.current;
                if (loop && !e.currentTarget.paused && ms >= loop.end) {
                  seekToMs(loop.start, true);
                  return;
                }
                if (!loop && (!syncMode || !e.currentTarget.paused)) {
                  const hit = cues.findIndex((c) => c.start <= ms && ms < c.end);
                  if (hit >= 0 && hit !== selectedIndex) {
                    onSelectCueIndex(hit);
                  }
                }
              }}
            />
          )}
          {!useNative && primaryOverlay && (
            <div
              className="studio-video-overlay-grid"
              data-align={String(primaryOverlay.align)}
              data-testid="video-subtitle-overlay"
            >
              <div className="studio-video-subtitle-box">{primaryOverlay.nodes}</div>
            </div>
          )}
        </div>
      ) : (
        <div
          className="subtitle-live-preview studio-standalone-preview"
          data-testid="subtitle-live-preview"
          data-preview-size={previewSize}
          data-preview-contrast={previewContrast ? "high" : "normal"}
          data-align={String(primaryOverlay?.align ?? 2)}
        >
          <span className="subtitle-preview-caption">
            Altyazı önizlemesi · Satır #{selectedIndex + 1} ({cues.length} toplam)
          </span>
          <p className="subtitle-preview-text">
            {primaryOverlay ? primaryOverlay.nodes : "Önizlenecek satır seçin."}
          </p>
        </div>
      )}

      {video && compactControls && (
        <div
          className="studio-compact-seek-bar"
          onClick={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
          onKeyDown={(e) => e.stopPropagation()}
        >
          <span className="studio-compact-time">
            {formatTimestampMs(currentMs).slice(0, 8)}
          </span>
          <input
            type="range"
            aria-label="Video konum çubuğu"
            min={0}
            max={Math.max(1000, durationMs)}
            step={250}
            value={Math.min(Math.max(0, currentMs), Math.max(1000, durationMs))}
            disabled={busy}
            onChange={(e) => {
              const nextMs = Number(e.target.value);
              seekToMs(nextMs);
              if (cues.length > 0) {
                let hit = cues.findIndex((c) => c.start <= nextMs && nextMs <= c.end);
                if (hit < 0) {
                  hit = cues.findIndex((c) => c.start > nextMs);
                  if (hit > 0) hit -= 1;
                  if (hit < 0) hit = cues.length - 1;
                }
                if (hit >= 0) onSelectCueIndex(hit);
              }
            }}
            className="studio-compact-seek"
          />
          <span className="studio-compact-time">
            {formatTimestampMs(durationMs).slice(0, 8)}
          </span>
        </div>
      )}

      {video && !compactControls && (
        <div className="studio-video-controls">
          <div className="studio-video-seek-row">
            <input
              type="range"
              aria-label="Video konumu"
              className="studio-video-seek"
              style={{ "--studio-seek-position": `${durationMs > 0 ? Math.min(100, Math.max(0, (currentMs / durationMs) * 100)) : 0}%` } as CSSProperties}
              min={0}
              max={Math.max(durationMs, 1)}
              value={Math.min(currentMs, Math.max(durationMs, 1))}
              disabled={busy}
              onChange={(e) => seekToMs(Number(e.target.value), false, syncMode)}
            />
            <span className="studio-video-clock">
              {formatTimestampMs(currentMs)} / {formatTimestampMs(durationMs)}
            </span>
          </div>
          <div className="action-row studio-video-actions-row">
            <button type="button" className="studio-video-play" onClick={togglePlay} disabled={busy}
              aria-label={playing ? "Duraklat" : "Oynat"}>
              {playing ? <Pause size={15} aria-hidden="true" /> : <Play size={15} aria-hidden="true" />}
            </button>
            <div
              className="studio-video-volume"
              onWheel={(event) => {
                if (busy) return;
                event.preventDefault();
                const delta = event.deltaY < 0 ? 5 : -5;
                const next = Math.max(0, Math.min(100, effectiveVolume + delta));
                setMuted(next === 0);
                setVolume(next);
              }}
            >
              <button
                type="button"
                disabled={busy}
                aria-label={effectiveVolume === 0 ? "Sesi aç" : "Sesi kapat"}
                onClick={() => {
                  if (volume === 0) setVolume(100);
                  setMuted(effectiveVolume > 0);
                }}
              >
                {effectiveVolume === 0 ? <VolumeX size={15} aria-hidden="true" /> : <Volume2 size={15} aria-hidden="true" />}
              </button>
              <div className="studio-video-volume-popover">
                <input
                  type="range"
                  min={0}
                  max={100}
                  step={1}
                  value={effectiveVolume}
                  style={{ "--studio-volume-position": `${effectiveVolume}%` } as CSSProperties}
                  aria-label="Video ses seviyesi"
                  title={`Ses seviyesi: %${effectiveVolume}`}
                  disabled={busy}
                  onChange={(event) => {
                    const nextVol = Number(event.target.value);
                    setMuted(false);
                    setVolume(nextVol);
                  }}
                />
                <span className="studio-video-volume-pct" aria-live="polite">%{effectiveVolume}</span>
              </div>
            </div>
            <select
                className="studio-video-speed"
                data-video-tip="Oynatma hızı"
                aria-label="Oynatma hızı"
                disabled={busy}
                value={String(speed)}
                onChange={(e) => handleSpeedChange(Number(e.target.value))}
              >
                {SPEED_OPTIONS.map((opt) => (
                  <option key={opt} value={String(opt)}>
                    {opt}×
                  </option>
                ))}
              </select>
            <button type="button" className="studio-video-icon-btn" disabled={busy || !cues[selectedIndex]} onClick={jumpToSelectedCue}
              aria-label="Seçili satıra git" data-video-tip="Seçili satıra git">
              <LocateFixed size={15} aria-hidden="true" />
            </button>
            <button type="button" className={`studio-video-icon-btn${loopCue ? " is-active" : ""}`} disabled={busy || !selectedCue}
              aria-label="Satırı döngüde oynat" aria-pressed={loopCue}
              data-video-tip={loopCue ? "Satır döngüsünü kapat" : "Seçili satırı döngüde oynat"}
              onClick={() => {
                const next = !loopCue;
                setLoopCue(next);
                if (next && selectedCue) seekToMs(selectedCue.start, true);
              }}>
              <Repeat size={15} aria-hidden="true" />
            </button>
            <div className="studio-video-step-group" role="group" aria-label="Video sarma">
              <button type="button" disabled={busy} aria-label="3 saniye geri sar" data-video-tip="3 saniye geri sar (Alt+←)" onClick={() => seekToMs(currentMs - 3000)}>
                <Rewind size={15} aria-hidden="true" />
              </button>
              <button type="button" disabled={busy} aria-label="3 saniye ileri sar" data-video-tip="3 saniye ileri sar (Alt+→)" onClick={() => seekToMs(currentMs + 3000)}>
                <FastForward size={15} aria-hidden="true" />
              </button>
            </div>
            {useNative && audioTracks.length > 1 && (
              <label className="studio-preview-audio-track" title="Önizleme ses izi">
                <span>Ses</span>
                <select
                  aria-label="Önizleme ses izi"
                  value={audioTrackId ?? ""}
                  disabled={busy}
                  onChange={(event) => {
                    const id = Number(event.target.value);
                    void nativeVideoSetAudioTrack(id).then(() => {
                      setAudioTrackId(id);
                      onAudioTrackChange?.(audioTracks.findIndex((track) => track.id === id));
                    }).catch(() => onAudioTrackError?.("Ses izi değiştirilemedi."));
                  }}
                >
                  {audioTrackId === undefined && <option value="">Ses izi seç</option>}
                  {audioTracks.map((track, index) => {
                    const cleaned = (track.name || "")
                      .replace(/^(?:Kayıt|Track|Ses\s*izi)\s*\d+\s*[-–:]\s*/i, "")
                      .replace(/^\[(.+)\]$/, "$1")
                      .trim();
                    const label = cleaned ? `${index + 1}-${cleaned}` : `${index + 1}-Ses`;
                    return (
                      <option key={track.id} value={track.id}>
                        {label}
                      </option>
                    );
                  })}
                </select>
              </label>
            )}
            {showFineSeek && (
            <div className="studio-video-step-group" role="group" aria-label="Hassas sarma">
              {([
                [-500, "0,5 saniye geri al", ChevronsLeft],
                [500, "0,5 saniye ileri al", ChevronsRight],
                [-100, "0,1 saniye geri al", ChevronLeft],
                [100, "0,1 saniye ileri al", ChevronRight],
              ] as const).map(([delta, label, Icon]) => (
                <button key={delta} type="button" disabled={busy} aria-label={label} data-video-tip={label}
                  onClick={() => seekToMs(currentMs + delta, false, true)}>
                  <Icon size={15} aria-hidden="true" />
                </button>
              ))}
              {frameStep !== undefined && <>
                <button type="button" data-video-tip="Yaklaşık bir kare geri al" aria-label="Yaklaşık bir kare geri al" disabled={busy}
                  onClick={() => seekToMs(Math.round(currentMs - frameStep), false, true)}><StepBack size={15} aria-hidden="true" /></button>
                <button type="button" data-video-tip="Yaklaşık bir kare ileri al" aria-label="Yaklaşık bir kare ileri al" disabled={busy}
                  onClick={() => seekToMs(Math.round(currentMs + frameStep), false, true)}><StepForward size={15} aria-hidden="true" /></button>
              </>}
            </div>
            )}
          </div>
          {syncMode && <details className="studio-video-sync-tools" open={wideVideoLayout || timeToolsOpen}
            onToggle={(event) => { if (!wideVideoLayout) setTimeToolsOpen(event.currentTarget.open); }}>
            <summary>Video zaman kontrolleri</summary>
            <div className="action-row">
              <form className="action-row" onSubmit={(e) => {
                e.preventDefault();
                const match = /^(\d{1,5}):([0-5]\d):([0-5]\d)[,.](\d{3})$/.exec(jumpTime.trim());
                if (!match) { setJumpError("HH:MM:SS,mmm biçimini kullanın."); return; }
                const ms = (+match[1] * 3600 + +match[2] * 60 + +match[3]) * 1000 + +match[4];
                if (durationMs > 0 && ms > durationMs) { setJumpError("Video süresi dışında."); return; }
                setJumpError(""); seekToMs(ms, false, true);
              }}>
                <input aria-label="Video hedef zamanı" placeholder="00:00:00,000" value={jumpTime} onChange={(e) => setJumpTime(e.target.value)} disabled={busy} required />
                <button type="submit" disabled={busy}>Zamana git</button>
              </form>
            </div>
            {jumpError && <FeedbackNotice as="small" role="alert">{jumpError}</FeedbackNotice>}
           
          </details>}
        </div>
      )}
    </section>
  );
}
