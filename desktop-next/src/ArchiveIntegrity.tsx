import ArchiveSectionBody from "./ArchiveSectionBody";
import { FeedbackNotice } from "./FeedbackNotice";
import { useRef, useState } from "react";
import { CheckCircle2, ChevronDown, ChevronRight, Copy, Film, FolderOpen, GitCompareArrows, Radar, ShieldCheck, Square, X } from "lucide-react";
import {
  cancelArchiveIntegrity,
  compareArchiveIntegrity,
  createArchiveIntegrity,
  enrichPosterMetadata,
  fetchTmdbPosterPreview,
  fetchTmdbQuickDetail,
  findArchiveDuplicates,
  openImdbPage,
  scanMissingEpisodes,
  searchTmdbPosters,
  setArchiveIntegritySource,
  type IntegrityReport,
  type MissingEpisodesReport,
} from "./services/native";
import NativeDrop from "./NativeDrop";

import type { ReleaseOperation } from "./ReleaseOperations";

const PAGE_SIZE = 50;

export default function ArchiveIntegrity({ onOperation, unified, active = true }: {
  onOperation?: (operation: ReleaseOperation) => void;
  unified?: boolean;
  active?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [report, setReport] = useState<IntegrityReport>();
  const [missingReport, setMissingReport] = useState<MissingEpisodesReport>();
  const [expandedSeasons, setExpandedSeasons] = useState<Set<number>>(() => new Set());
  const [stagedName, setStagedName] = useState<string | null>(null);
  const posterTokenRef = useRef(0);

  async function stageSource(dropId?: number) {
    setError("");
    try {
      const name = await setArchiveIntegritySource(dropId);
      if (name) {
        setStagedName(name);
        setReport(undefined);
        setMissingReport(undefined);
        setExpandedSeasons(new Set());
        setMissingPoster(undefined);
        void loadShowPoster(name, true);
        setMessage(`Seçilen kaynak: ${name}`);
      }
    } catch (cause) {
      setError(typeof cause === "object" && cause !== null && "message" in cause
        ? String(cause.message) : "Kaynak seçilemedi.");
    }
  }

  async function clearSource() {
    posterTokenRef.current += 1;
    setStagedName(null);
    setReport(undefined);
    setMissingReport(undefined);
    setExpandedSeasons(new Set());
    setMissingPoster(undefined);
    setMessage("");
    setError("");
    try {
      await setArchiveIntegritySource(undefined, true);
    } catch {
      // Ignore clear failures.
    }
  }
  const [missingPoster, setMissingPoster] = useState<{
    title: string;
    originalTitle?: string;
    year: string;
    kind: string;
    overview: string;
    image?: string;
    imdbId?: string;
    imdbRating?: string;
    genres?: string;
    network?: string;
    tmdbRating?: string;
  }>();
  const [page, setPage] = useState(0);

  async function loadShowPoster(rawTitle: string, preferSeries = true) {
    const token = ++posterTokenRef.current;
    const cleaned = rawTitle
      .replace(/\.(zip|rar|7z|mkv|mp4|avi|mov|wmv)$/i, "")
      .replace(/\(\s*(?:19|20)\d{2}[^)]*\)/g, "")
      .replace(/\[[^\]]*\]/g, "")
      .replace(/[._]+/g, " ")
      .replace(/\b(?:2160p|1080p|720p|480p|4k|uhd|webrip|web-dl|web|bluray|bdrip|brrip|hdrip|hdtv|remux|proper|repack|10bit|8bit|2ch|6ch|aac|ac3|dts|ddp?\d(?:\.\d)?|x264|x265|hevc|h\.?264|h\.?265).*$/i, "")
      .replace(/\bS\d{1,2}(?:\s*E\d{1,3})?\b/gi, "")
      .replace(/\b(?:season|sezon)\s*\d{1,2}\b/gi, "")
      .replace(/\b\d{1,2}\.\s*(?:season|sezon)\b/gi, "")
      .replace(/\b(?:19|20)\d{2}\s*$/, "")
      .replace(/[-–—]+$/g, "")
      .replace(/\s+/g, " ")
      .trim() || rawTitle.trim();
    const yearMatch = rawTitle.match(/(?:19|20)\d{2}/);
    const hasSeasonTag = /\bS\d{1,2}\b|\b(?:season|sezon)\s*\d{1,2}\b|\b\d{1,2}\.\s*(?:season|sezon)\b/i.test(rawTitle);
    const year = hasSeasonTag ? undefined : yearMatch?.[0];
    try {
      let kind: "Dizi" | "Film" = preferSeries ? "Dizi" : "Film";
      let list = await searchTmdbPosters(cleaned, kind, year);
      if (list.length === 0 && year) {
        list = await searchTmdbPosters(cleaned, kind);
      }
      if (list.length === 0) {
        kind = preferSeries ? "Film" : "Dizi";
        list = await searchTmdbPosters(cleaned, kind, year);
      }
      if (list.length === 0 && year) {
        list = await searchTmdbPosters(cleaned, kind);
      }
      const first = list[0];
      if (!first || posterTokenRef.current !== token) return;
      // Show basic card immediately and fetch poster image + TMDB/IMDb details in parallel.
      setMissingPoster({
        title: first.title,
        originalTitle: first.originalTitle ?? undefined,
        year: first.year,
        kind: "",
        overview: first.overview,
      });
      if (first.posterPath) {
        void fetchTmdbPosterPreview(first.posterPath)
          .then((img) => {
            if (posterTokenRef.current !== token) return;
            setMissingPoster((cur) => (cur && cur.title === first.title ? { ...cur, image: img } : cur));
          })
          .catch(() => {});
      }
      // Fast TMDB-only detail request (~150ms): populates type pill, network, genres & TMDB score immediately.
      void fetchTmdbQuickDetail(first.id, kind)
        .then((quick) => {
          if (posterTokenRef.current !== token || !quick) return;
          setMissingPoster((cur) => (
            cur && cur.title === first.title
              ? {
                ...cur,
                kind: quick.mediaLabel || cur.kind || kind,
                ...(quick.genres ? { genres: quick.genres } : {}),
                ...(quick.network ? { network: quick.network } : {}),
                ...(quick.tmdbRating ? { tmdbRating: quick.tmdbRating } : {}),
                ...(!cur.overview && quick.overview ? { overview: quick.overview } : {}),
              }
              : cur
          ));
        })
        .catch(() => {});
      void enrichPosterMetadata({
        provider: "tmdb",
        providerId: first.id,
        kind,
        overview: first.overview,
      })
        .then((meta) => {
          if (posterTokenRef.current !== token) return;
          setMissingPoster((cur) => (
            cur && cur.title === first.title
              ? {
                ...cur,
                kind: meta?.mediaLabel || kind,
                ...(meta?.imdbId ? { imdbId: meta.imdbId } : {}),
                ...(meta?.imdbRating ? { imdbRating: meta.imdbRating } : {}),
                ...(meta?.genres ? { genres: meta.genres } : {}),
                ...(meta?.network ? { network: meta.network } : {}),
                ...(meta?.tmdbRating ? { tmdbRating: meta.tmdbRating } : {}),
                ...(!cur.overview && meta?.translatedOverview ? { overview: meta.translatedOverview } : {}),
              }
              : cur
          ));
        })
        .catch(() => {
          if (posterTokenRef.current !== token) return;
          setMissingPoster((cur) => (cur && cur.title === first.title && !cur.kind ? { ...cur, kind } : cur));
        });
    } catch {
      // Poster enrichment is optional; keep the staged source visible.
    }
  }

  async function run(mode: "create" | "compare" | "duplicates" | "missing", dropId?: number) {
    const id = Date.now();
    const title = {
      create: "Bütünlük kaydı oluştur",
      compare: "Eski kayıtla karşılaştır",
      duplicates: "Aynı içerikli kopyaları bul",
      missing: "Eksik bölüm radarı",
    }[mode];
    const publish = (state: ReleaseOperation["state"], detail: string) => onOperation?.({ id, title, state, detail });
    publish("active", "Arşiv bütünlüğü");
    setBusy(true);
    setError("");
    setReport(undefined);
    setMissingReport(undefined);
    setMessage(
      mode === "create"
        ? "Bütünlük kaydı oluşturuluyor…"
        : mode === "compare"
          ? "Eski bütünlük kaydıyla karşılaştırılıyor…"
          : mode === "missing"
            ? "Klasördeki bölümler TMDB/TVmaze ile karşılaştırılıyor…"
            : "Aynı içerikli kopyalar taranıyor…",
    );
    try {
      if (mode === "create") {
        const saved = await createArchiveIntegrity(dropId);
        setMessage(`${saved.name} kaydedildi · ${saved.files} dosya`);
      } else if (mode === "missing") {
        const radar = await scanMissingEpisodes();
        setMissingReport(radar);
        const autoOpen = new Set(radar.seasons.filter((s) => s.presentCount > 0).map((s) => s.season));
        if (autoOpen.size === 0 && radar.seasons[0]) autoOpen.add(radar.seasons[0].season);
        setExpandedSeasons(autoOpen);
        if (!missingPoster) {
          void loadShowPoster(radar.showTitle);
        }
        setMessage(
          radar.totalMissing === 0
            ? `${radar.showTitle} (${radar.provider}) · Tüm bölümler tam (${radar.totalPresent} bölüm).`
            : `${radar.showTitle} (${radar.provider}) · ${radar.totalPresent} mevcut, ${radar.totalMissing} eksik bölüm bulundu.`,
        );
      } else {
        const compared = await (mode === "compare" ? compareArchiveIntegrity() : findArchiveDuplicates());
        setReport(compared);
        setPage(0);
        setMessage(mode === "duplicates"
          ? compared.total === 0 ? "Aynı içerikli kopya bulunamadı." : `${compared.total} dosya aynı içerik gruplarında bulundu.`
          : `${compared.total} dosya karşılaştırma sonucunda listelendi.`);
      }
      publish("done", "Tamamlandı.");
    } catch (cause) {
      setMessage("");
      if (typeof cause === "object" && cause !== null && "code" in cause && cause.code === "cancelled") {
        setMessage("Tarama durduruldu.");
        publish("cancelled", "İptal edildi.");
      } else {
        publish("failed", "Bütünlük denetimi tamamlanamadı.");
        setError(typeof cause === "object" && cause !== null && "message" in cause
          ? String(cause.message) : "Bütünlük denetimi tamamlanamadı.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function stop() {
    try {
      await cancelArchiveIntegrity();
    } catch {
      setError("Durdurma isteği gönderilemedi.");
    }
  }

  const start = page * PAGE_SIZE;
  return (
    <section className={`archive-preview${unified ? " archive-section-panel" : ""}`} aria-labelledby={unified ? undefined : "archive-integrity-title"} aria-label={unified ? "Dosya bütünlüğü" : undefined}>
      {unified ? (
        <div className="archive-unified-topbar archive-action-bar">
          <div className="archive-topbar-left archive-action-group">
            <button className="release-primary" type="button" disabled={busy} onClick={() => void stageSource()}>
              <FolderOpen size={14} aria-hidden="true" /> Dosya / Klasör seç
            </button>
            {(stagedName || missingPoster || report || missingReport) && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void clearSource()}
              >
                <X size={13} aria-hidden="true" /> Temizle
              </button>
            )}
            {busy && (
              <button type="button" onClick={() => void stop()}>
                <Square size={12} aria-hidden="true" /> Taramayı durdur
              </button>
            )}
          </div>
        </div>
      ) : (
        <>
          <h2 id="archive-integrity-title">Dosya bütünlüğü</h2>
          <div className="action-row">
            <button type="button" disabled={busy} onClick={() => void run("create")}>Bütünlük kaydı oluştur</button>
            <button type="button" disabled={busy} onClick={() => void run("compare")}>Eski kayıtla karşılaştır</button>
            <button type="button" disabled={busy} onClick={() => void run("duplicates")}>Aynı içerikli kopyaları bul</button>
            {busy && <button type="button" onClick={() => void stop()}>Taramayı durdur</button>}
          </div>
        </>
      )}
      <ArchiveSectionBody unified={unified}>
          {unified && active && (
            <NativeDrop
              hint="Bütünlük kontrolü için klasör, dosya, ZIP veya RAR bırakın (bırakıldığında otomatik çalışmaz)."
              disabled={busy}
              hidden={Boolean(stagedName || missingPoster || report || missingReport)}
              onChoose={(drop) => void stageSource(drop.id)}
            />
          )}
          {unified && stagedName && !missingPoster && (
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 8,
                padding: "7px 10px",
                borderRadius: 8,
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-card-alt)",
                fontSize: "calc(12px * var(--font-scale))",
              }}
            >
              <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                <strong>Hazır kaynak:</strong> {stagedName}
              </span>
              <button
                type="button"
                disabled={busy}
                aria-label="Seçilen kaynağı kaldır"
                style={{ height: 24, minHeight: 24, padding: "0 6px" }}
                onClick={() => void clearSource()}
              >
                <X size={12} aria-hidden="true" />
              </button>
            </div>
          )}
          {unified && missingPoster && (
            <div
              style={{
                display: "flex",
                alignItems: "flex-start",
                gap: 12,
                padding: "10px 12px",
                borderRadius: 10,
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-card-alt)",
              }}
            >
              {missingPoster.image && (
                <img
                  src={missingPoster.image}
                  alt={missingPoster.originalTitle || missingPoster.title}
                  style={{ width: 62, height: 93, objectFit: "cover", borderRadius: 7, flexShrink: 0 }}
                />
              )}
              <div style={{ flex: "1 1 auto", minWidth: 0, display: "flex", flexDirection: "column", gap: 5 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                  <strong style={{ fontSize: "calc(14.5px * var(--font-scale))" }}>
                    {missingPoster.originalTitle && missingPoster.originalTitle.toLowerCase() !== missingPoster.title.toLowerCase()
                      ? `${missingPoster.originalTitle} (${missingPoster.title})`
                      : missingPoster.title}
                    {missingPoster.year ? ` (${missingPoster.year})` : ""}
                  </strong>
                  {missingPoster.kind && (
                    <span style={{ fontSize: "calc(11px * var(--font-scale))", padding: "1px 7px", borderRadius: 999, border: "1px solid var(--border-subtle)", color: "var(--text-muted)" }}>
                      {missingPoster.kind}
                    </span>
                  )}
                </div>
                {(missingPoster.network || missingPoster.genres || missingPoster.tmdbRating) && (
                  <div style={{ fontSize: "calc(11px * var(--font-scale))", color: "var(--text-muted)" }}>
                    {[
                      "TMDB",
                      missingPoster.network,
                      missingPoster.genres,
                      missingPoster.tmdbRating ? `★ ${missingPoster.tmdbRating}` : undefined,
                    ].filter(Boolean).join(" · ")}
                  </div>
                )}
                {missingPoster.overview && (
                  <p style={{ margin: 0, lineHeight: 1.4, fontSize: "calc(11.5px * var(--font-scale))", color: "var(--text-muted)", display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
                    {missingPoster.overview}
                  </p>
                )}
              </div>
              {(missingPoster.imdbRating || missingPoster.imdbId) && (
                <button
                  type="button"
                  disabled={!missingPoster.imdbId}
                  title={missingPoster.imdbId ? "IMDb sayfasını tarayıcıda aç" : "IMDb puanı"}
                  onClick={() => {
                    if (missingPoster.imdbId) void openImdbPage(missingPoster.imdbId);
                  }}
                  style={{
                    flexShrink: 0,
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 5,
                    height: 28,
                    minHeight: 28,
                    padding: "0 9px",
                    borderRadius: 6,
                    fontWeight: 700,
                    fontSize: "calc(12px * var(--font-scale))",
                    color: "#000000",
                    background: "#f5c518",
                    border: "1px solid #d4a60a",
                    cursor: missingPoster.imdbId ? "pointer" : "default",
                  }}
                >
                  <span style={{ fontWeight: 900, letterSpacing: "-0.03em", fontSize: "calc(11px * var(--font-scale))" }}>IMDb</span>
                  {missingPoster.imdbRating && <span>★ {missingPoster.imdbRating}</span>}
                </button>
              )}
            </div>
          )}
          {unified && (
            <div
              className="action-row"
              style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 2, marginBottom: 4 }}
            >
              <button type="button" disabled={busy} onClick={() => void run("create")}>
                <ShieldCheck size={13} aria-hidden="true" /> Bütünlük kaydı oluştur
              </button>
              <button type="button" disabled={busy} onClick={() => void run("compare")}>
                <GitCompareArrows size={13} aria-hidden="true" /> Eski kayıtla karşılaştır
              </button>
              <button type="button" disabled={busy} onClick={() => void run("duplicates")}>
                <Copy size={13} aria-hidden="true" /> Aynı içerikli kopyaları bul
              </button>
              <button
                type="button"
                disabled={busy || Boolean(missingPoster?.kind && missingPoster.kind.includes("Film"))}
                title={missingPoster?.kind && missingPoster.kind.includes("Film") ? "Eksik bölüm radarı yalnızca diziler için kullanılır." : undefined}
                onClick={() => void run("missing")}
              >
                <Radar size={13} aria-hidden="true" /> Eksik bölüm radarı
              </button>
            </div>
          )}
          {unified && !report && !missingReport && !stagedName && !missingPoster && <p className="operation-hint">Önce bir klasör/dosya bırakın veya seçin, ardından aşağıdaki işlemlerden birine tıklayın.</p>}
        {message && <FeedbackNotice role="status" tone={busy ? "progress" : message === "Tarama durduruldu." ? "warning" : (report && report.issues > 0) || (missingReport && missingReport.totalMissing > 0) ? "warning" : "success"}>{message}</FeedbackNotice>}
        {error && <FeedbackNotice role="alert">{error}</FeedbackNotice>}
        {missingReport && (() => {
          const totalEpisodes = missingReport.totalPresent + missingReport.totalMissing;
          const pct = totalEpisodes > 0 ? Math.round((missingReport.totalPresent / totalEpisodes) * 100) : 0;
          return (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 10,
                  flexWrap: "wrap",
                  padding: "8px 12px",
                  borderRadius: 9,
                  border: "1px solid var(--border-subtle)",
                  background: "var(--bg-card-alt)",
                  fontSize: "calc(11.5px * var(--font-scale))",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <span style={{ padding: "2px 8px", borderRadius: 999, background: "rgba(15, 118, 110, 0.12)", color: "var(--accent-teal, #0f766e)", fontWeight: 600 }}>
                    {missingReport.totalPresent} Mevcut
                  </span>
                  <span style={{
                    padding: "2px 8px",
                    borderRadius: 999,
                    fontWeight: 600,
                    background: missingReport.totalMissing > 0 ? "rgba(217, 119, 6, 0.14)" : "rgba(15, 118, 110, 0.12)",
                    color: missingReport.totalMissing > 0 ? "#b45309" : "var(--accent-teal, #0f766e)",
                  }}>
                    {missingReport.totalMissing > 0 ? `${missingReport.totalMissing} Eksik` : "Eksik yok"}
                  </span>
                  <span style={{ color: "var(--text-muted)" }}>
                    {missingReport.seasons.length} Sezon · %{pct} tamamlandı
                  </span>
                  <span style={{ fontSize: "calc(11px * var(--font-scale))", padding: "1px 7px", borderRadius: 999, border: "1px solid var(--border-subtle)", color: "var(--text-muted)" }}>
                    {missingReport.provider}
                  </span>
                </div>
                <div style={{ height: 6, borderRadius: 999, background: "var(--border-subtle)", overflow: "hidden", width: 180, flexShrink: 0 }}>
                  <div style={{ width: `${pct}%`, height: "100%", borderRadius: 999, background: missingReport.totalMissing > 0 ? "#f59e0b" : "var(--accent-teal, #0f766e)" }} />
                </div>
              </div>

              <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: "calc(100vh - 340px)", minHeight: 160, overflowY: "auto", paddingRight: 4, boxSizing: "border-box" }}>
                {missingReport.seasons.map((s) => {
                  const seasonPct = s.totalEpisodes > 0 ? Math.round((s.presentCount / s.totalEpisodes) * 100) : 0;
                  const isOpen = expandedSeasons.has(s.season);
                  const missingNums = new Set(
                    s.missingEpisodes
                      .map((label) => {
                        const m = label.match(/E(\d{1,3})/i);
                        return m ? Number(m[1]) : NaN;
                      })
                      .filter((n) => Number.isFinite(n)),
                  );
                  const showChips = s.totalEpisodes > 0 && s.totalEpisodes <= 60;
                  const files = s.presentFiles ?? [];
                  return (
                    <div
                      key={s.season}
                      style={{
                        borderRadius: 9,
                        border: "1px solid var(--border-subtle)",
                        background: "var(--bg-card)",
                        overflow: "hidden",
                        flexShrink: 0,
                      }}
                    >
                      <button
                        type="button"
                        aria-expanded={isOpen}
                        onClick={() => {
                          setExpandedSeasons((prev) => {
                            const next = new Set(prev);
                            if (next.has(s.season)) next.delete(s.season);
                            else next.add(s.season);
                            return next;
                          });
                        }}
                        style={{
                          width: "100%",
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: 8,
                          flexWrap: "wrap",
                          padding: "8px 12px",
                          border: "none",
                          borderRadius: 0,
                          background: isOpen ? "var(--bg-card-alt)" : "transparent",
                          cursor: "pointer",
                          textAlign: "left",
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          {isOpen ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                          <strong style={{ fontSize: "calc(13px * var(--font-scale))" }}>
                            Sezon {String(s.season).padStart(2, "0")}
                          </strong>
                          <span style={{ fontSize: "calc(11.5px * var(--font-scale))", color: "var(--text-muted)" }}>
                            {s.presentCount} / {s.totalEpisodes} bölüm (%{seasonPct})
                          </span>
                        </div>
                        {s.missingEpisodes.length === 0 ? (
                          <span className="naming-ep-lang-badge" style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                            <CheckCircle2 size={12} aria-hidden="true" /> Tam
                          </span>
                        ) : (
                          <span style={{
                            fontSize: "calc(11px * var(--font-scale))",
                            fontWeight: 600,
                            padding: "2px 8px",
                            borderRadius: 999,
                            background: "rgba(217, 119, 6, 0.14)",
                            color: "#b45309",
                            border: "1px solid rgba(217, 119, 6, 0.35)",
                          }}>
                            {s.missingEpisodes.length} eksik
                          </span>
                        )}
                      </button>
                      {isOpen && (
                        <div style={{ padding: "8px 12px 10px", display: "flex", flexDirection: "column", gap: 8, borderTop: "1px solid var(--border-subtle)" }}>
                          {showChips ? (
                            <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                              {Array.from({ length: s.totalEpisodes }, (_, idx) => {
                                const epNum = idx + 1;
                                const isMissing = missingNums.has(epNum);
                                const label = `E${String(epNum).padStart(2, "0")}`;
                                return (
                                  <span
                                    key={label}
                                    title={isMissing ? `S${String(s.season).padStart(2, "0")}${label} eksik` : `S${String(s.season).padStart(2, "0")}${label} mevcut`}
                                    style={{
                                      display: "inline-flex",
                                      alignItems: "center",
                                      gap: 3,
                                      padding: "2px 7px",
                                      borderRadius: 5,
                                      fontSize: "calc(11px * var(--font-scale))",
                                      fontWeight: isMissing ? 700 : 500,
                                      border: isMissing
                                        ? "1px solid rgba(217, 119, 6, 0.55)"
                                        : "1px solid rgba(15, 118, 110, 0.3)",
                                      background: isMissing
                                        ? "rgba(217, 119, 6, 0.14)"
                                        : "rgba(15, 118, 110, 0.1)",
                                      color: isMissing ? "#b45309" : "var(--accent-teal, #0f766e)",
                                    }}
                                  >
                                    {isMissing ? "!" : "✓"} {label}
                                  </span>
                                );
                              })}
                            </div>
                          ) : s.missingEpisodes.length > 0 ? (
                            <div style={{ fontSize: "calc(11.5px * var(--font-scale))", color: "#b45309" }}>
                              Eksikler: {s.missingEpisodes.join(", ")}
                            </div>
                          ) : null}
                          <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                            <span style={{ fontSize: "calc(11px * var(--font-scale))", fontWeight: 600, color: "var(--text-muted)" }}>
                              Klasördeki dosyalar ({files.length}):
                            </span>
                            {files.length > 0 ? (
                              <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                                {files.map((file) => (
                                  <div
                                    key={file}
                                    style={{
                                      display: "flex",
                                      alignItems: "center",
                                      gap: 6,
                                      fontSize: "calc(11.5px * var(--font-scale))",
                                      padding: "3px 7px",
                                      borderRadius: 5,
                                      background: "var(--bg-card-alt)",
                                      overflow: "hidden",
                                      textOverflow: "ellipsis",
                                      whiteSpace: "nowrap",
                                    }}
                                    title={file}
                                  >
                                    <Film size={12} style={{ flexShrink: 0, color: "var(--accent-teal, #0f766e)" }} aria-hidden="true" />
                                    <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{file}</span>
                                  </div>
                                ))}
                              </div>
                            ) : (
                              <span style={{ fontSize: "calc(11px * var(--font-scale))", color: "var(--text-muted)" }}>
                                Bu sezonda klasörde video dosyası bulunamadı.
                              </span>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })()}
        {report && <>
          <p>{Object.entries(report.counts).map(([status, count]) => `${status}: ${count}`).join(" · ")}</p>
          {report.issues > 0 && <p>{report.issues} okuma hatası bulundu.</p>}
          {report.total > report.rows.length && <p>İlk {report.rows.length} dosya listeleniyor.</p>}
          {report.rows.length > 0 && <div className="integrity-results">
            <table className="subtitle-grid" aria-label="Dosya bütünlüğü sonucu">
              <thead><tr><th>Dosya</th><th>Sonuç</th><th>Bayt</th><th>SHA-256</th></tr></thead>
              <tbody>
                {report.rows.slice(start, start + PAGE_SIZE).map((row) => (
                  <tr key={row.path}>
                    <td>{row.path}</td><td>{row.status}{row.group === undefined ? "" : ` · Grup ${row.group}`}</td><td>{row.bytes}</td><td><code>{row.sha256}</code></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>}
          {report.rows.length > PAGE_SIZE && <div className="action-row">
            <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)}>Önceki sayfa</button>
            <span>{start + 1}–{Math.min(start + PAGE_SIZE, report.rows.length)} / {report.rows.length}</span>
            <button type="button" disabled={start + PAGE_SIZE >= report.rows.length}
              onClick={() => setPage(page + 1)}>Sonraki sayfa</button>
          </div>}
        </>}
      </ArchiveSectionBody>
    </section>
  );
}
