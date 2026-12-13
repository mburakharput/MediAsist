import { FeedbackNotice, type FeedbackTone } from "./FeedbackNotice";
import { useState } from "react";
import { Film, Wrench, RefreshCw, PlaySquare, Scissors, Download } from "lucide-react";
import {
  inspectDevelopmentMedia,
  planDevelopmentTracks,
  applyDevelopmentRemux,
  syncDevelopmentInternalTitle,
  exportDevelopmentTrack,
  clipDevelopmentVideo,
  getDevelopmentMediaComponents,
  type MediaReport,
  type SubtitlePlan,
  type MediaComponentsSummary,
} from "./services/native";

export default function DevelopmentMedia() {
  const [components, setComponents] = useState<MediaComponentsSummary>();
  const [filename, setFilename] = useState("Bölüm.mkv");
  const [report, setReport] = useState<MediaReport>();
  const [plan, setPlan] = useState<SubtitlePlan>();
  const [confirmRemux, setConfirmRemux] = useState(false);
  const [extractTrackId, setExtractTrackId] = useState("0");
  const [extractFormat, setExtractFormat] = useState("srt");
  const [extractTarget, setExtractTarget] = useState("cikti.srt");
  const [clipStartMs, setClipStartMs] = useState("0");
  const [clipEndMs, setClipEndMs] = useState("5000");
  const [clipTarget, setClipTarget] = useState("kesit.mkv");
  const [statusMessage, setStatusMessage] = useState<string>();
  const [statusTone, setStatusTone] = useState<FeedbackTone>("info");
  const [loading, setLoading] = useState(false);

  function checkComponents() {
    getDevelopmentMediaComponents().then(setComponents).catch(() => {});
  }

  async function handleInspect() {
    setLoading(true);
    setStatusTone("progress");
    setStatusMessage(undefined);
    setConfirmRemux(false);
    try {
      const rep = await inspectDevelopmentMedia(filename, "mkvmerge");
      setReport(rep);
      const p = await planDevelopmentTracks(filename);
      setPlan(p);
      setStatusTone("success");
      setStatusMessage(`İncelendi: ${rep.tracks.length} parça bulundu.`);
    } catch (err) {
      setStatusTone("error");
      setStatusMessage(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleRemuxConfirmed() {
    if (!plan) return;
    setLoading(true);
    setStatusTone("progress");
    try {
      const res = await applyDevelopmentRemux(filename, {
        keptSubtitles: plan.kept,
        defaultSubtitleId: plan.defaultId,
        audioKept: undefined,
        audioNames: undefined,
      });
      setConfirmRemux(false);
      setStatusTone("success");
      setStatusMessage(`Remux tamamlandı: ${res.target} (Yedek: ${res.backup || "Yok"})`);
    } catch (err) {
      setStatusTone("error");
      setStatusMessage(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleSyncTitle() {
    setLoading(true);
    setStatusTone("progress");
    try {
      const res = await syncDevelopmentInternalTitle(filename);
      setStatusTone("success");
      setStatusMessage(`İç başlık güncellendi: "${res.title}" (${res.target})`);
    } catch (err) {
      setStatusTone("error");
      setStatusMessage(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleExtractTrack() {
    setLoading(true);
    setStatusTone("progress");
    try {
      const res = await exportDevelopmentTrack(
        filename,
        Number(extractTrackId) || 0,
        extractFormat,
        extractTarget,
      );
      setStatusTone("success");
      setStatusMessage(`İz dışa aktarıldı: ${res.outputPath} (${res.bytes} bayt)`);
    } catch (err) {
      setStatusTone("error");
      setStatusMessage(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleClipVideo() {
    setLoading(true);
    setStatusTone("progress");
    try {
      const res = await clipDevelopmentVideo(
        filename,
        Number(clipStartMs) || 0,
        Number(clipEndMs) || 5000,
        "mkv",
        clipTarget,
      );
      setStatusTone("success");
      setStatusMessage(`Kesit oluşturuldu: ${res.outputPath} (${res.bytes} bayt)`);
    } catch (err) {
      setStatusTone("error");
      setStatusMessage(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="dev-panel development-panel" aria-label="Geliştirme medya yönetimi">
      <div className="panel-header">
        <div className="panel-title-group">
          <Film size={18} aria-hidden="true" />
          <h2>MKV Merkezi · Medya İnceleme, Remux ve Dışa Aktarma</h2>
        </div>
        <button type="button" onClick={checkComponents} className="btn-secondary">
          Bileşenleri Denetle
        </button>
      </div>

      {components && Array.isArray(components.groups) && (
        <div className="components-status" data-testid="media-components-summary">
          <p>
            <strong>Bileşen Durumu:</strong>{" "}
            {components.allCompatible ? "Tüm araçlar uyumlu" : "Eksik veya uyumsuz araçlar var"}
          </p>
          <div className="components-list">
            {components.groups.map((g) => (
              <span key={g.group} className={`tag tag-${g.status === "compatible" ? "ok" : "warn"}`}>
                {g.group}: {g.status}
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="action-row media-controls">
        <label htmlFor="media-filename">Medya Dosyası:</label>
        <input
          id="media-filename"
          value={filename}
          disabled={loading}
          onChange={(e) => setFilename(e.target.value)}
        />
        <button type="button" onClick={handleInspect} disabled={loading || !filename}>
          <RefreshCw size={14} /> İncele
        </button>
        {report && (
          <>
            <button
              type="button"
              onClick={() => setConfirmRemux(true)}
              disabled={loading || !plan}
            >
              <PlaySquare size={14} /> Remux Uygula
            </button>
            <button type="button" onClick={handleSyncTitle} disabled={loading}>
              <Wrench size={14} /> Başlığı Eşitle
            </button>
          </>
        )}
      </div>

      {confirmRemux && plan && (
        <div className="confirmation-box" role="region" aria-label="Remux onay paneli">
          <p>
            <strong>Remux Onayı:</strong> {filename} dosyasında {plan.kept.length} altyazı izi
            korunacak, {plan.removed.length} iz çıkarılacak. Çıktı doğrulanmadan kaynak dosya
            değiştirilmez.
          </p>
          <div className="action-row">
            <button type="button" onClick={handleRemuxConfirmed} disabled={loading}>
              Onayla ve Remux Başlat
            </button>
            <button type="button" onClick={() => setConfirmRemux(false)} disabled={loading}>
              Vazgeç
            </button>
          </div>
        </div>
      )}

      {(loading || statusMessage) && (
        <FeedbackNotice className="status-banner" role="status" tone={loading ? "progress" : statusTone}>
          {loading ? "Medya işlemi devam ediyor…" : statusMessage}
        </FeedbackNotice>
      )}

      {report && (
        <div className="tracks-summary" data-testid="tracks-summary">
          <h3>Parçalar ({report.tracks.length})</h3>
          <ul>
            {report.tracks.map((t) => (
              <li key={t.id}>
                #{t.id} [{t.kind}] {t.codec || "Bilinmiyor"} · {t.language || "und"}{" "}
                {t.name ? `("${t.name}")` : ""} {t.isDefault ? "★ Varsayılan" : ""}
              </li>
            ))}
          </ul>

          <div className="action-row">
            <label htmlFor="media-extract-id">İz No</label>
            <input
              id="media-extract-id"
              className="compact-input"
              value={extractTrackId}
              onChange={(e) => setExtractTrackId(e.target.value)}
            />
            <label htmlFor="media-extract-fmt">Biçim</label>
            <select
              id="media-extract-fmt"
              value={extractFormat}
              onChange={(e) => setExtractFormat(e.target.value)}
            >
              <option value="srt">SRT</option>
              <option value="ass">ASS</option>
              <option value="vtt">VTT</option>
              <option value="aac">AAC</option>
              <option value="flac">FLAC</option>
            </select>
            <label htmlFor="media-extract-target">Çıktı</label>
            <input
              id="media-extract-target"
              value={extractTarget}
              onChange={(e) => setExtractTarget(e.target.value)}
            />
            <button type="button" onClick={handleExtractTrack} disabled={loading}>
              <Download size={14} /> İzi Dışa Aktar
            </button>
          </div>

          <div className="action-row">
            <label htmlFor="media-clip-start">Başlangıç (ms)</label>
            <input
              id="media-clip-start"
              className="compact-input"
              value={clipStartMs}
              onChange={(e) => setClipStartMs(e.target.value)}
            />
            <label htmlFor="media-clip-end">Bitiş (ms)</label>
            <input
              id="media-clip-end"
              className="compact-input"
              value={clipEndMs}
              onChange={(e) => setClipEndMs(e.target.value)}
            />
            <label htmlFor="media-clip-target">Kesit adı</label>
            <input
              id="media-clip-target"
              value={clipTarget}
              onChange={(e) => setClipTarget(e.target.value)}
            />
            <button type="button" onClick={handleClipVideo} disabled={loading}>
              <Scissors size={14} /> Kesit Al
            </button>
          </div>
        </div>
      )}

      {plan && (
        <div className="plan-summary" data-testid="subtitles-plan">
          <p>
            <strong>Altyazı Planı:</strong> {plan.kept.length} tutulacak, {plan.removed.length}{" "}
            silinecek, {plan.unclear.length} belirsiz.
          </p>
          {plan.defaultId !== null && plan.defaultId !== undefined && (
            <p>Varsayılan Altyazı: #{plan.defaultId}</p>
          )}
        </div>
      )}
    </section>
  );
}
