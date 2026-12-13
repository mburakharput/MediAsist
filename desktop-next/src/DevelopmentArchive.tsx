import ArchiveSectionBody from "./ArchiveSectionBody";
import { FeedbackNotice, type FeedbackTone } from "./FeedbackNotice";
import { useState } from "react";
import { FilePlus2, FileSearch, FolderOpen } from "lucide-react";
import NativeDrop from "./NativeDrop";
import { auditSelectedSubtitleSeason, importReleaseMediaArchive, lookupReleaseArchive, openDroppedArchive,
  scanDevelopmentArchive, scanReleaseArchive, selectReleaseShow,
  type ReleaseProviderResult } from "./services/native";
import type { ArchiveMediaGroup, ArchiveSummary } from "./types/contracts";

type ScanState =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "ready"; summary: ArchiveSummary }
  | { kind: "error"; message: string };

const number = new Intl.NumberFormat("tr-TR");

export default function DevelopmentArchive({ onSelect, release = false, active = true, unified }: {
  onSelect?: (group: ArchiveMediaGroup) => void;
  release?: boolean;
  active?: boolean;
  unified?: boolean;
}) {
  const [state, setState] = useState<ScanState>({ kind: "idle" });
  const [importing, setImporting] = useState(false);
  const [importStatus, setImportFeedback] = useState<{ message: string; tone?: FeedbackTone }>({ message: "" });
  function setImportStatus(message: string, tone?: FeedbackTone) {
    setImportFeedback({ message, tone });
  }
  const [liveResults, setLiveResults] = useState<Record<string, ReleaseProviderResult>>({});

  async function refreshGroupLive(group: ArchiveMediaGroup, forceRefresh = true) {
    setImporting(true);
    setImportStatus(`${group.title} çevrimiçi bilgileri sorgulanıyor…`);
    try {
      const res = await lookupReleaseArchive(group.key, group.title, group.year, group.series, forceRefresh);
      setLiveResults((prev) => ({ ...prev, [group.key]: res }));
      setImportStatus(`${group.title}: TVmaze (${res.tvmazeStatus || "—"}) · IMDb (${res.imdbRating || res.imdbStatus})`);
    } catch (error) {
      setImportStatus(typeof error === "object" && error !== null && "message" in error
        ? String(error.message) : "Çevrimiçi arşiv sorgusu tamamlanamadı.");
    } finally {
      setImporting(false);
    }
  }

  async function chooseCandidate(group: ArchiveMediaGroup, showId: number) {
    setImporting(true);
    try {
      await selectReleaseShow(group.key, showId);
      await refreshGroupLive(group, true);
    } catch (error) {
      setImportStatus(typeof error === "object" && error !== null && "message" in error
        ? String(error.message) : "Dizi seçimi kaydedilemedi.");
      setImporting(false);
    }
  }
  async function importArchive() {
    setImporting(true);
    setImportStatus("Arşiv dosyası seçiliyor ve taranıyor…");
    try {
      const result = await importReleaseMediaArchive();
      setImportStatus(`${result.files} dosya çıkarıldı. Çalışma klasörü: ${result.folder}`, !result.summary || result.summary.issues > 0 ? "warning" : "success");
      if (result.summary) setState({ kind: "ready", summary: result.summary });
    } catch (error) {
      const message = typeof error === "object" && error !== null && "message" in error
        ? String(error.message) : "Arşiv içe aktarılamadı.";
      setImportStatus(message, message === "Seçim iptal edildi." ? "warning" : "error");
    } finally {
      setImporting(false);
    }
  }

  async function auditSubtitles() {
    setImporting(true);
    setImportStatus("Altyazı denetimi yürütülüyor…");
    try {
      const { summary } = await auditSelectedSubtitleSeason();
      setImportStatus(`Altyazı denetimi: ${summary.episodes} bölüm · ${summary.trSubtitles} Türkçe altyazı · ${summary.qualityIssues} kalite bulgusu`);
    } catch (error) {
      if (typeof error === "object" && error !== null && "code" in error && error.code === "cancelled") return;
      setImportStatus(typeof error === "object" && error !== null && "message" in error
        ? String(error.message) : "Altyazı denetimi tamamlanamadı.");
    } finally {
      setImporting(false);
    }
  }

  async function openDrop(drop: { id: number; name: string }) {
    setImporting(true);
    setImportStatus(`${drop.name} açılıyor ve taranıyor…`);
    try {
      const result = await openDroppedArchive(drop.id);
      if (result.summary) setState({ kind: "ready", summary: result.summary });
      setImportStatus(result.kind === "folder" ? `${drop.name} tarandı.`
        : `${result.files} dosya çıkarıldı. Çalışma klasörü: ${result.folder}`, !result.summary || result.summary.issues > 0 ? "warning" : "success");
    } catch (error) {
      const message = typeof error === "object" && error !== null && "message" in error
        ? String(error.message) : "Bırakılan öğe açılamadı.";
      setImportStatus(message, message === "Seçim iptal edildi." ? "warning" : "error");
    } finally {
      setImporting(false);
    }
  }

  async function scan() {
    setImportStatus("");
    setState({ kind: "running" });
    try {
      setState({ kind: "ready", summary: await (release ? scanReleaseArchive() : scanDevelopmentArchive()) });
    } catch (error) {
      const message = typeof error === "object" && error !== null && "message" in error
        ? String(error.message)
        : "Arşiv taranamadı.";
      setState({ kind: "error", message });
    }
  }

  const summary = state.kind === "ready" ? state.summary : undefined;
  return (
    <section
      className={`archive-preview${release && unified ? " archive-section-panel" : ""}`}
      aria-labelledby={!release ? "archive-preview-title" : undefined}
      aria-label={release ? "Arşiv envanteri" : undefined}
    >
      {release && unified ? (
        <div className="archive-unified-topbar archive-action-bar">
          <div className="archive-topbar-left archive-action-group">
            <button className="release-primary" type="button" onClick={scan} disabled={importing || state.kind === "running"}>
              <FolderOpen size={14} aria-hidden="true" /> Arşivi tara
            </button>
            <button type="button" title="ZIP, RAR, 7Z veya RAR arşiv parçası seç" onClick={() => void importArchive()} disabled={importing || state.kind === "running"}>
              <FilePlus2 size={14} aria-hidden="true" /> Dosya seç
            </button>
            <button type="button" onClick={() => void auditSubtitles()} disabled={importing || state.kind === "running"}>
              <FileSearch size={13} aria-hidden="true" /> Altyazıları kontrol et
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="archive-preview-heading">
            {!release && <h2 id="archive-preview-title">Arşiv envanteri</h2>}
            <button className="release-primary" type="button" onClick={scan} disabled={importing || state.kind === "running"}>
              Arşivi tara
            </button>
          </div>
          {release && <div className="action-row">
            <button type="button" title="ZIP, RAR, 7Z veya RAR arşiv parçası seç" onClick={() => void importArchive()} disabled={importing || state.kind === "running"}>Dosya seç</button>
            <button type="button" onClick={() => void auditSubtitles()} disabled={importing || state.kind === "running"}>Altyazıları kontrol et</button>
          </div>}
        </>
      )}
      <ArchiveSectionBody unified={release && unified}>
        {release && active && <NativeDrop hint="Envanter için klasör, ZIP, RAR veya 7Z bırakın."
          action="Bırakılan öğeyi aç" disabled={importing || state.kind === "running"} hidden={Boolean(summary)}
          onChoose={(drop) => void openDrop(drop)} />}
        {importStatus.message && <FeedbackNotice role="status" tone={importStatus.tone}>{importStatus.message}</FeedbackNotice>}
        <FeedbackNotice role="status" tone={state.kind === "running" ? "progress" : state.kind === "error" ? "error" : summary?.issues ? "warning" : "success"}>
          {state.kind === "running" && "Arşiv taranıyor…"}
          {state.kind === "error" && state.message}
          {summary && (number.format(summary.files) + " dosya · " + number.format(BigInt(summary.bytes)) + " bayt")}
        </FeedbackNotice>
        {summary && summary.issues > 0 && (
          <FeedbackNotice tone="warning">{number.format(summary.issues)} girdi işlenemedi.</FeedbackNotice>
        )}
        {summary?.cacheUnreadable && <FeedbackNotice role="status">TVmaze önbelleği okunamadı.</FeedbackNotice>}
        {release && summary && summary.issues > 0 && (
          <p>Envanter tamamlanamadığı için eksik bölüm hesabı gösterilmiyor.</p>
        )}
        {summary && summary.mediaGroups.length > 0 && (
          <>
            <p>{number.format(summary.videoFiles)} video · {number.format(summary.mediaGroupCount)} dizi/film grubu</p>
            <ul aria-label="Dizi ve film grupları">
              {summary.mediaGroups.map((group) => (
                <li key={group.key}>
                  {onSelect ? (
                    <button type="button" onClick={() => onSelect(group)}>
                      {group.title}{group.year ? " · " + group.year : ""}
                    </button>
                  ) : <strong>{group.title}{group.year ? " · " + group.year : ""}</strong>}
                  <span>{group.series ? number.format(group.episodes) + " bölüm" : number.format(group.files) + " dosya"}</span>
                  {release && (
                    <button type="button" disabled={importing || state.kind === "running"}
                      onClick={() => void refreshGroupLive(group, true)}>
                      TVmaze / IMDb sorgula
                    </button>
                  )}
                  {release && liveResults[group.key] && (
                    <div>
                      <p>
                        TVmaze: {liveResults[group.key].matchedTitle || liveResults[group.key].tvmazeStatus}
                        {" · "}IMDb: {liveResults[group.key].imdbRating || liveResults[group.key].imdbStatus}
                        {liveResults[group.key].missingCount !== null && (
                          <> · {liveResults[group.key].missingCount} eksik bölüm{liveResults[group.key].missing.length > 0 ? ` (${liveResults[group.key].missing.join(", ")})` : ""}</>
                        )}
                      </p>
                      {Boolean(liveResults[group.key].missingLinks?.length) && <details>
                        <summary>Eksik bölümlerin TVmaze bağlantıları</summary>
                        <ul>{liveResults[group.key].missingLinks?.map((link) => (
                          <li key={link.code}>
                            <label>{link.code}{link.title ? ` · ${link.title}` : ""}
                              <input readOnly value={link.url} onFocus={(event) => event.currentTarget.select()} />
                            </label>
                            <button type="button" onClick={async () => {
                              try {
                                await navigator.clipboard.writeText(link.url);
                                setImportStatus(`${link.code} bağlantısı kopyalandı.`);
                              } catch {
                                setImportStatus("Bağlantıyı seçip Ctrl+C ile kopyalayabilirsin.");
                              }
                            }}>Kopyala</button>
                          </li>
                        ))}</ul>
                      </details>}
                      {liveResults[group.key].candidates.length > 0 && (
                        <ul className="provider-candidates">
                          {liveResults[group.key].candidates.map((cand) => (
                            <li key={cand.id}>
                              <button type="button" disabled={importing}
                                onClick={() => void chooseCandidate(group, cand.id)}>
                                {cand.name}{cand.premiered ? ` · ${cand.premiered}` : ""}
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}
                  {release && group.series && (group.cachedCoverage ? (
                    <details>
                      <summary>TVmaze önbelleği · {group.cachedCoverage.missingCount} eksik bölüm</summary>
                      <p>{group.cachedCoverage.expected > 0
                        ? `Yayınlanmış ${group.cachedCoverage.expected} bölümün ${group.cachedCoverage.expected - group.cachedCoverage.missingCount} tanesi arşivde.`
                        : "Önbellekte yayınlanmış bölüm verisi yok."}</p>
                      {group.cachedCoverage.missing.length > 0 && <p>{group.cachedCoverage.missing.join(", ")}
                        {group.cachedCoverage.missingCount > group.cachedCoverage.missing.length && "…"}</p>}
                    </details>
                  ) : summary.issues === 0 && !summary.cacheUnreadable && <span>TVmaze eşleşmesi önbellekte yok.</span>)}
                </li>
              ))}
            </ul>
            {summary.mediaGroupCount > summary.mediaGroups.length && <p>İlk 20 grup gösteriliyor.</p>}
          </>
        )}
        {summary && summary.sample.length > 0 && (
          <ul aria-label="Arşiv dosyaları">
            {summary.sample.map((file) => (
              <li key={file.path}>
                <span>{file.path}</span>
                <span>{number.format(BigInt(file.bytes))} bayt</span>
              </li>
            ))}
          </ul>
        )}
        {summary && summary.files > summary.sample.length && (
          <p>İlk {number.format(summary.sample.length)} dosya gösteriliyor.</p>
        )}
      </ArchiveSectionBody>
    </section>
  );
}
