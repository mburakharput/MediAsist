import { FeedbackNotice } from "./FeedbackNotice";
import { useState } from "react";
import { ArchiveRestore, Download, FolderSearch, History, RefreshCw, RotateCcw, ShieldAlert } from "lucide-react";
import {
  applyReleaseBackupRestore,
  exportReleaseRecoveryCsv,
  listDevelopmentRenameHistory,
  previewReleaseBackupRestore,
  resumeDevelopmentTransfer,
  scanReleaseRecoveryFolder,
  undoDevelopmentTransfer,
  undoReleaseRecoveryJournal,
  type DevelopmentRenameHistoryEntry,
  type ReleaseRecoveryScanDto,
  type RestorePreviewPlan,
} from "./services/native";

export default function ReleaseRecovery() {
  const [tab, setTab] = useState<"remnants" | "journals">("remnants");
  const [scan, setScan] = useState<ReleaseRecoveryScanDto>();
  const [transferHistory, setTransferHistory] = useState<DevelopmentRenameHistoryEntry[]>([]);
  const [restorePlan, setRestorePlan] = useState<RestorePreviewPlan>();
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  function extractError(cause: unknown): string {
    return typeof cause === "object" && cause !== null && "message" in cause
      ? String((cause as { message: unknown }).message)
      : "Kurtarma işlemi başarısız.";
  }

  async function handleScan(pickNewFolder: boolean) {
    setBusy(true);
    setError("");
    setStatus("Kurtarma adayları taranıyor…");
    setRestorePlan(undefined);
    try {
      const result = await scanReleaseRecoveryFolder(pickNewFolder);
      setScan(result);
      setStatus(
        `${result.folder}: ${result.remnants.length} yedek/kalıntı · ${result.journals.length} işlem günlüğü bulundu.`,
      );
      try {
        setTransferHistory(await listDevelopmentRenameHistory(true));
      } catch {
        // Optional session transfer history
      }
    } catch (cause) {
      if (typeof cause === "object" && cause !== null && "code" in cause && cause.code === "cancelled") {
        setStatus("Tarama iptal edildi.");
        return;
      }
      setError(extractError(cause));
    } finally {
      setBusy(false);
    }
  }

  async function handleExportCsv() {
    setBusy(true);
    setError("");
    setStatus("Kurtarma denetim raporu dışa aktarılıyor…");
    try {
      const saved = await exportReleaseRecoveryCsv();
      setStatus(`Kurtarma denetim raporu kaydedildi: ${saved}`);
    } catch (cause) {
      setError(extractError(cause));
    } finally {
      setBusy(false);
    }
  }

  async function handlePreviewRestore(backupFile: string) {
    setBusy(true);
    setError("");
    setStatus("Yedek geri yükleme planı hazırlanıyor…");
    try {
      const plan = await previewReleaseBackupRestore(backupFile);
      setRestorePlan(plan);
      setStatus("Yedek doğrulandı; aşağıdaki özeti onaylayarak geri yükleyebilirsiniz.");
    } catch (cause) {
      setError(extractError(cause));
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmRestore() {
    if (!restorePlan) return;
    setBusy(true);
    setError("");
    setStatus("Yedek geri yükleniyor…");
    try {
      const restored = await applyReleaseBackupRestore(restorePlan, true);
      setRestorePlan(undefined);
      setStatus(`Güvenli geri yükleme tamamlandı: ${restored} (.backup dosyası korundu).`);
      await handleScan(false);
    } catch (cause) {
      setError(extractError(cause));
    } finally {
      setBusy(false);
    }
  }

  async function handleUndoJournal(id: string) {
    setBusy(true);
    setError("");
    setStatus("Taşıma işlemi geri alınıyor…");
    try {
      const restored = await undoReleaseRecoveryJournal(id);
      setStatus(`İşlem geri alındı · ${restored}`);
      await handleScan(false);
    } catch (cause) {
      setError(extractError(cause));
    } finally {
      setBusy(false);
    }
  }

  async function handleUndoTransfer(id: string) {
    setBusy(true);
    setError("");
    setStatus("Klasörler arası taşıma geri alınıyor…");
    try {
      const restored = await undoDevelopmentTransfer(id);
      setStatus(`İki klasörlü aktarım geri alındı · ${restored}`);
      setTransferHistory(await listDevelopmentRenameHistory(true));
    } catch (cause) {
      setError(extractError(cause));
    } finally {
      setBusy(false);
    }
  }

  async function handleResumeTransfer(id: string) {
    setBusy(true);
    setError("");
    setStatus("Yarım kalan taşıma tamamlanıyor…");
    try {
      const done = await resumeDevelopmentTransfer(id);
      setStatus(`Yarım kalan aktarım tamamlandı · ${done}`);
      setTransferHistory(await listDevelopmentRenameHistory(true));
    } catch (cause) {
      setError(extractError(cause));
    } finally {
      setBusy(false);
    }
  }

  const [journalQuery, setJournalQuery] = useState("");
  const query = journalQuery.trim().toLocaleLowerCase("tr");
  const matchesQuery = (...fields: (string | undefined)[]) =>
    fields.some((field) => field?.toLocaleLowerCase("tr").includes(query));
  const journals = (scan?.journals ?? []).filter((entry) =>
    !query || matchesQuery(entry.source, entry.target, entry.status, entry.id,
      entry.kind === "legacy" ? "Python Günlüğü" : "Taşıma Günlüğü",
      entry.status === "review" ? "hata çökme kesinti inceleme" : ""));
  const transfers = transferHistory.filter((entry) =>
    !query || matchesQuery(entry.source, entry.target, entry.status, entry.id, "İki Klasör Aktarımı"));

  return (
    <div className="release-recovery">
      <div className="workspace-page-toolbar">
        <nav className="archive-seg-tabs workspace-header-tabs" aria-label="Kurtarma görünümü">
          <button type="button" aria-pressed={tab === "remnants"} onClick={() => setTab("remnants")}>
            <ArchiveRestore size={14} aria-hidden="true" /> Yedek ve Kalıntılar
          </button>
          <button type="button" aria-pressed={tab === "journals"} onClick={() => setTab("journals")}>
            <History size={14} aria-hidden="true" /> İşlem Günlükleri ve Geri Alma
          </button>
        </nav>
        <div className="action-row workspace-page-actions">
          <button type="button" className="release-primary" disabled={busy} onClick={() => void handleScan(true)}>
            <FolderSearch size={14} aria-hidden="true" /> Klasör seç ve tara
          </button>
          {scan && (
            <button type="button" disabled={busy} onClick={() => void handleScan(false)}>
              <RefreshCw size={14} aria-hidden="true" /> Yenile
            </button>
          )}
          {scan && scan.remnants.length > 0 && (
            <button type="button" disabled={busy} onClick={() => void handleExportCsv()}>
              <Download size={16} /> CSV raporu kaydet
            </button>
          )}
        </div>
      </div>

      {error && <FeedbackNotice role="alert">{error}</FeedbackNotice>}
      {status && <FeedbackNotice role="status">{status}</FeedbackNotice>}

      {restorePlan && (
        <section className="studio-sync-banner" aria-label="Yedek geri yükleme onayı">
          <h3>
            <ShieldAlert size={17} /> Güvenli Yedek Geri Yükleme Onayı
          </h3>
          <p>
            Hedef: <strong>{restorePlan.destination}</strong> · Boyut: {restorePlan.size} bayt · İzler (V/A/S):{" "}
            {restorePlan.tracks.join("/")} · SHA-256: <code>{restorePlan.sha256.slice(0, 16)}…</code>
          </p>
          <div className="action-row">
            <button type="button" className="release-primary" disabled={busy} onClick={() => void handleConfirmRestore()}>
              Onayla ve geri yükle (.backup korunur)
            </button>
            <button type="button" disabled={busy} onClick={() => setRestorePlan(undefined)}>
              Vazgeç
            </button>
          </div>
        </section>
      )}

      {tab === "remnants" && (
        <section className="release-data-panel">
          <h2>Yedek (.backup) ve Kesintili MKV Kalıntıları</h2>
          <table aria-label="Kurtarma kalıntı listesi">
            <thead>
              <tr>
                <th>Dosya</th>
                <th>Tür</th>
                <th>İzler (V/A/S)</th>
                <th>Durum</th>
                <th>İşlem</th>
              </tr>
            </thead>
            <tbody>
              {scan?.remnants.map((item) => (
                <tr key={item.file}>
                  <td>{item.file.split(/[/\\]/).pop() ?? item.file}</td>
                  <td>{item.kind}</td>
                  <td>
                    {item.video_izi}/{item.ses_izi}/{item.altyazi_izi}
                  </td>
                  <td>{item.status}</td>
                  <td>
                    {item.kind === "backup" && item.status.includes("KURTARMA ADAYI") ? (
                      <button type="button" disabled={busy} onClick={() => void handlePreviewRestore(item.file)}>
                        <RotateCcw size={15} /> Önizle ve geri yükle
                      </button>
                    ) : (
                      <span>{item.aciklama}</span>
                    )}
                  </td>
                </tr>
              ))}
              {(!scan || scan.remnants.length === 0) && (
                <tr>
                  <td colSpan={5} className="operation-hint">
                    {scan
                      ? "Taranan klasörde .backup, .temp.mkv veya .failed.mkv kalıntısı bulunamadı."
                      : "Remux kalıntıları ve yedekleri için klasör seçin."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </section>
      )}

      {tab === "journals" && (
        <section className="release-data-panel">
          <h2>
            <History size={18} /> Yeniden Adlandırma ve Aktarım Günlükleri
          </h2>
          <div className="action-row recovery-journal-search">
            <label>İşlem geçmişinde ara
              <input type="search" value={journalQuery} onChange={(event) => setJournalQuery(event.target.value)}
                placeholder="Dosya, durum veya hedef" />
            </label>
          </div>
          <table aria-label="Kurtarma günlük listesi">
            <thead>
              <tr>
                <th>Tür</th>
                <th>Kaynak</th>
                <th>Hedef</th>
                <th>Durum</th>
                <th>İşlem</th>
              </tr>
            </thead>
            <tbody>
              {journals.map((entry) => (
                <tr key={entry.id}>
                  <td>{entry.kind === "legacy" ? "Python Günlüğü" : "Taşıma Günlüğü"}</td>
                  <td>{entry.source}</td>
                  <td>{entry.target || "—"}</td>
                  <td>{entry.status}</td>
                  <td>
                    {entry.canUndo ? (
                      <button type="button" disabled={busy} onClick={() => void handleUndoJournal(entry.id)}>
                        <RotateCcw size={15} /> Güvenli geri al
                      </button>
                    ) : (
                      <span>{entry.status === "review" ? "Çökme/kesinti: elle inceleyin" : "Tamamlandı"}</span>
                    )}
                  </td>
                </tr>
              ))}
              {transfers.map((tr) => (
                <tr key={`tr-${tr.id}`}>
                  <td>İki Klasör Aktarımı</td>
                  <td>{tr.source}</td>
                  <td>{tr.target}</td>
                  <td>{tr.status}</td>
                  <td>
                    {tr.canUndo && (
                      <button type="button" disabled={busy} onClick={() => void handleUndoTransfer(tr.id)}>
                        Aktarımı geri al
                      </button>
                    )}
                    {tr.canResume && (
                      <button type="button" disabled={busy} onClick={() => void handleResumeTransfer(tr.id)}>
                        Yarım kalanı tamamla
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {journals.length === 0 && transfers.length === 0 && (
                <tr>
                  <td colSpan={5} className="operation-hint">
                    {query ? "Aramayla eşleşen işlem bulunamadı." : scan
                      ? "Taranan klasörde işlem günlüğü (.mediasist-move-*.jsonl / Islemler.jsonl) bulunamadı."
                      : "Günlükleri ve geri alınabilir taşımaları görmek için klasör tarayın."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
