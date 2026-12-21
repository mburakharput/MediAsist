import ArchiveSectionBody from "./ArchiveSectionBody";
import { FeedbackNotice } from "./FeedbackNotice";
import { useState } from "react";
import { Copy, GitCompareArrows, Radar, ShieldCheck, Square } from "lucide-react";
import { cancelArchiveIntegrity, compareArchiveIntegrity, createArchiveIntegrity, findArchiveDuplicates, scanMissingEpisodes, type IntegrityReport, type MissingEpisodesReport } from "./services/native";

import type { ReleaseOperation } from "./ReleaseOperations";

const PAGE_SIZE = 50;

export default function ArchiveIntegrity({ onOperation, unified }: {
  onOperation?: (operation: ReleaseOperation) => void;
  unified?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [report, setReport] = useState<IntegrityReport>();
  const [missingReport, setMissingReport] = useState<MissingEpisodesReport>();
  const [page, setPage] = useState(0);

  async function run(mode: "create" | "compare" | "duplicates" | "missing") {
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
        const saved = await createArchiveIntegrity();
        setMessage(`${saved.name} kaydedildi · ${saved.files} dosya`);
      } else if (mode === "missing") {
        const radar = await scanMissingEpisodes();
        setMissingReport(radar);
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
            <button className="release-primary" type="button" disabled={busy} onClick={() => void run("create")}>
              <ShieldCheck size={14} aria-hidden="true" /> Bütünlük kaydı oluştur
            </button>
            <button type="button" disabled={busy} onClick={() => void run("compare")}>
              <GitCompareArrows size={13} aria-hidden="true" /> Eski kayıtla karşılaştır
            </button>
            <button type="button" disabled={busy} onClick={() => void run("duplicates")}>
              <Copy size={13} aria-hidden="true" /> Aynı içerikli kopyaları bul
            </button>
            <button type="button" disabled={busy} onClick={() => void run("missing")}>
              <Radar size={13} aria-hidden="true" /> Eksik bölüm radarı
            </button>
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
          {unified && !report && !missingReport && <p className="operation-hint">Bütünlük kaydı oluşturun, kayıtları karşılaştırın, kopyaları arayın veya eksik bölümleri tarayın.</p>}
        {message && <FeedbackNotice role="status" tone={busy ? "progress" : message === "Tarama durduruldu." ? "warning" : (report && report.issues > 0) || (missingReport && missingReport.totalMissing > 0) ? "warning" : "success"}>{message}</FeedbackNotice>}
        {error && <FeedbackNotice role="alert">{error}</FeedbackNotice>}
        {missingReport && (
          <div className="integrity-results">
            <table className="subtitle-grid" aria-label="Eksik bölüm radarı sonucu">
              <thead><tr><th>Sezon</th><th>Mevcut / Toplam</th><th>Durum / Eksik Bölümler</th></tr></thead>
              <tbody>
                {missingReport.seasons.map((s) => (
                  <tr key={s.season}>
                    <td>Sezon {String(s.season).padStart(2, "0")}</td>
                    <td>{s.presentCount} / {s.totalEpisodes}</td>
                    <td>
                      {s.missingEpisodes.length === 0
                        ? <span className="naming-ep-lang-badge">Tam</span>
                        : s.missingEpisodes.join(", ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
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
