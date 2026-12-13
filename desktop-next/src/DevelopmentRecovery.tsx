import { FeedbackNotice } from "./FeedbackNotice";
import { useState } from "react";
import {
  applyDevelopmentRestore,
  getDevelopmentOperations,
  previewDevelopmentRestore,
  scanDevelopmentRecovery,
  type OperationCenterSnapshot,
  type RecoveryFinding,
  type RestorePreviewPlan,
} from "./services/native";

export default function DevelopmentRecovery() {
  const [findings, setFindings] = useState<RecoveryFinding[]>([]);
  const [operations, setOperations] = useState<OperationCenterSnapshot>();
  const [backupRel, setBackupRel] = useState("");
  const [restorePlan, setRestorePlan] = useState<RestorePreviewPlan>();
  const [status, setStatus] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function handleScan() {
    setBusy(true);
    setStatus(undefined);
    try {
      const list = await scanDevelopmentRecovery();
      setFindings(list);
      const ops = await getDevelopmentOperations();
      setOperations(ops);
      setStatus(`Kurtarma taraması: ${list.length} kalıntı bulundu.`);
    } catch (error) {
      const msg =
        typeof error === "object" && error !== null && "message" in error
          ? String(error.message)
          : String(error);
      setStatus(`Hata: ${msg}`);
    } finally {
      setBusy(false);
    }
  }

  async function handlePreviewRestore() {
    if (!backupRel.trim()) return;
    setBusy(true);
    setRestorePlan(undefined);
    try {
      const plan = await previewDevelopmentRestore(backupRel.trim());
      setRestorePlan(plan);
      setStatus(`Geri yükleme önizlemesi hazır (${plan.size} bayt).`);
    } catch (error) {
      const msg =
        typeof error === "object" && error !== null && "message" in error
          ? String(error.message)
          : String(error);
      setStatus(`Hata: ${msg}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleApplyRestore() {
    if (!restorePlan) return;
    setBusy(true);
    try {
      const restored = await applyDevelopmentRestore(restorePlan);
      setRestorePlan(undefined);
      const ops = await getDevelopmentOperations();
      setOperations(ops);
      setStatus(`Yedek korundu, hedef geri yüklendi: ${restored}`);
    } catch (error) {
      const msg =
        typeof error === "object" && error !== null && "message" in error
          ? String(error.message)
          : String(error);
      setStatus(`Hata: ${msg}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="İşlem merkezi ve güvenli kurtarma geliştirme paneli">
      <h2>İşlem Merkezi ve Güvenli Kurtarma</h2>
      <div>
        <button type="button" disabled={busy} onClick={handleScan}>
          Kurtarma adaylarını tara
        </button>
      </div>

      {findings.length > 0 && (
        <ul data-testid="recovery-findings-list">
          {findings.map((f) => (
            <li key={f.file}>
              {f.kind} · {f.status} ({f.mkv_durumu})
            </li>
          ))}
        </ul>
      )}

      <div>
        <label htmlFor="dev-restore-backup">Yedek dosya (.backup)</label>{" "}
        <input
          id="dev-restore-backup"
          value={backupRel}
          disabled={busy}
          onChange={(e) => setBackupRel(e.target.value)}
        />{" "}
        <button type="button" disabled={busy || !backupRel.trim()} onClick={handlePreviewRestore}>
          Geri yükleme önizle
        </button>
        {restorePlan && (
          <button type="button" disabled={busy} onClick={handleApplyRestore}>
            Geri yüklemeyi onayla
          </button>
        )}
      </div>

      {operations && (
        <div data-testid="operation-center-summary">
          <p>{operations.activeStatus}</p>
          {operations.entries.slice(0, 3).map((entry) => (
            <div key={`${entry.taskId}-${entry.state}`}>
              [{entry.stateLabel}] {entry.message}
            </div>
          ))}
        </div>
      )}

      {status && <FeedbackNotice role="status">{status}</FeedbackNotice>}
    </section>
  );
}
