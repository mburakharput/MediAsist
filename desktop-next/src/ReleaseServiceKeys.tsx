import { FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useState, type FormEvent } from "react";
import { Check, Copy, Eye, EyeOff, Pencil, Plus, Trash2, X } from "lucide-react";
import {
  copyReleaseServiceKey,
  loadReleaseServiceKeys,
  removeReleaseServiceKey,
  revealReleaseServiceKey,
  saveReleaseServiceKey,
  type ReleaseService,
  type ServiceKeyStatus,
} from "./services/native";

const SERVICES = ["tmdb", "omdb", "google", "opensubtitles", "tvdb", "deepl", "microsoft"] as const;

const labels: Record<ReleaseService, string> = {
  tmdb: "TMDB",
  omdb: "OMDb",
  google: "Gemini API",
  opensubtitles: "OpenSubtitles",
  tvdb: "TheTVDB",
  deepl: "DeepL",
  microsoft: "Microsoft Translator",
};
const statusText = { missing: "Anahtar yok", stored: "Kayıtlı", unreadable: "Anahtar okunamadı" };

export default function ReleaseServiceKeys({ revision }: { revision: number }) {
  const [keys, setKeys] = useState<Partial<Record<ReleaseService, ServiceKeyStatus>>>({});
  const [editing, setEditing] = useState<ReleaseService | null>(null);
  const [token, setToken] = useState("");
  const [confirmRemove, setConfirmRemove] = useState<ReleaseService | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string>();
  const [error, setError] = useState<string>();
  const [revealed, setRevealed] = useState<Partial<Record<ReleaseService, string>>>({});
  const [showInput, setShowInput] = useState(false);

  useEffect(() => {
    let active = true;
    loadReleaseServiceKeys().then(
      (loaded) => {
        if (active) setKeys(loaded);
      },
      () => {
        if (active) setError("Servis anahtarlarının durumu okunamadı.");
      },
    );
    return () => {
      active = false;
    };
  }, [revision]);

  async function saveKey(svc: ReleaseService) {
    if (!token.trim()) return;
    setBusy(true);
    setError(undefined);
    setMessage(undefined);
    try {
      const status = await saveReleaseServiceKey(svc, token);
      setKeys((current) => ({ ...current, [svc]: status }));
      setRevealed((cur) => ({ ...cur, [svc]: undefined }));
      setToken("");
      setEditing(null);
      setShowInput(false);
      setMessage(`${labels[svc]} anahtarı şifrelenerek kaydedildi.`);
    } catch (cause) {
      setError(
        typeof cause === "object" && cause !== null && "message" in cause
          ? String(cause.message)
          : "Anahtar kaydedilemedi.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function removeKey(svc: ReleaseService) {
    setBusy(true);
    setError(undefined);
    setMessage(undefined);
    try {
      const status = await removeReleaseServiceKey(svc);
      setKeys((current) => ({ ...current, [svc]: status }));
      setRevealed((cur) => ({ ...cur, [svc]: undefined }));
      setConfirmRemove(null);
      if (editing === svc) {
        setEditing(null);
        setToken("");
      }
      setMessage(`${labels[svc]} anahtarı silindi.`);
    } catch (cause) {
      setError(
        typeof cause === "object" && cause !== null && "message" in cause
          ? String(cause.message)
          : "Anahtar silinemedi.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function copyKey(svc: ReleaseService) {
    setBusy(true);
    setError(undefined);
    setMessage(undefined);
    try {
      await copyReleaseServiceKey(svc);
      setMessage(`${labels[svc]} anahtarı panoya kopyalandı.`);
    } catch (cause) {
      setError(
        typeof cause === "object" && cause !== null && "message" in cause
          ? String(cause.message)
          : "Anahtar kopyalanamadı.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function toggleReveal(svc: ReleaseService) {
    if (revealed[svc]) {
      setRevealed((cur) => ({ ...cur, [svc]: undefined }));
      return;
    }
    setBusy(true);
    setError(undefined);
    try {
      const value = await revealReleaseServiceKey(svc);
      setRevealed((cur) => ({ ...cur, [svc]: value }));
    } catch (cause) {
      setError(
        typeof cause === "object" && cause !== null && "message" in cause
          ? String(cause.message)
          : "Anahtar okunamadı.",
      );
    } finally {
      setBusy(false);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>, svc: ReleaseService) {
    event.preventDefault();
    void saveKey(svc);
  }

  return (
    <div className="settings-key-list">
      {SERVICES.map((svc) => {
        const st = keys[svc];
        const visibleValue = revealed[svc];
        const isEditing = editing === svc;
        const isConfirming = confirmRemove === svc;
        return (
          <div key={svc} className="settings-key-row" style={{ flexDirection: "column", alignItems: "stretch" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6, width: "100%", minHeight: 28 }}>
              <div className="service-key-text" style={{ minWidth: 0, overflowWrap: "anywhere" }}>
                <strong>{labels[svc]}</strong> ·{" "}
                <span className={st === "stored" ? "settings-key-ok" : "settings-key-muted"}>
                  {st === "stored"
                    ? (visibleValue ?? "••••••••••••")
                    : st ? statusText[st] : "Kontrol ediliyor…"}
                </span>
              </div>
              <div className="action-row service-key-actions" style={{ flexShrink: 0, gap: 4 }}>
                {st === "stored" && (
                  <>
                    <button
                      type="button"
                      disabled={busy}
                      aria-label={visibleValue ? `${labels[svc]} anahtarını gizle` : `${labels[svc]} anahtarını göster`}
                      title={visibleValue ? "Anahtarı gizle" : "Anahtarı göster"}
                      onClick={() => void toggleReveal(svc)}
                    >
                      {visibleValue ? <EyeOff size={13} aria-hidden="true" /> : <Eye size={13} aria-hidden="true" />}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      aria-label={`${labels[svc]} anahtarını kopyala`}
                      title={`${labels[svc]} anahtarını panoya kopyala`}
                      onClick={() => void copyKey(svc)}
                    >
                      <Copy size={13} aria-hidden="true" />
                    </button>
                  </>
                )}
                <button
                  type="button"
                  disabled={busy}
                  aria-label={st === "stored" ? `${labels[svc]} anahtarını düzenle` : `${labels[svc]} anahtarı ekle`}
                  title={st === "stored" ? "Anahtarı düzenle" : "Anahtar ekle"}
                  onClick={() => {
                    if (isEditing) {
                      setEditing(null);
                      setToken("");
                      setShowInput(false);
                    } else {
                      setEditing(svc);
                      setToken("");
                      setShowInput(false);
                      setConfirmRemove(null);
                      setMessage(undefined);
                      setError(undefined);
                    }
                  }}
                >
                  {st === "stored" ? <Pencil size={13} aria-hidden="true" /> : <Plus size={13} aria-hidden="true" />}
                </button>
                {st === "stored" && (
                  <button
                    type="button"
                    disabled={busy}
                    aria-label={isConfirming ? `${labels[svc]} silmeyi onayla` : `${labels[svc]} anahtarını sil`}
                    title={isConfirming ? "Silmeyi onaylamak için tekrar tıklayın" : "Anahtarı sil"}
                    onClick={() => {
                      if (isConfirming) {
                        void removeKey(svc);
                      } else {
                        setConfirmRemove(svc);
                      }
                    }}
                  >
                    <Trash2 size={13} aria-hidden="true" />
                  </button>
                )}
              </div>
            </div>
            {isConfirming && (
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6, marginTop: 4, fontSize: "calc(11px * var(--font-scale))" }}>
                <span className="settings-key-muted">{labels[svc]} anahtarı silinsin mi?</span>
                <div className="action-row" style={{ gap: 4 }}>
                  <button type="button" disabled={busy} onClick={() => void removeKey(svc)}>Evet, sil</button>
                  <button type="button" disabled={busy} onClick={() => setConfirmRemove(null)}>Vazgeç</button>
                </div>
              </div>
            )}
            {isEditing && (
              <form
                onSubmit={(e) => handleSubmit(e, svc)}
                style={{ display: "flex", alignItems: "center", gap: 4, marginTop: 5, width: "100%" }}
              >
                <input
                  type={showInput ? "text" : "password"}
                  aria-label={`Yeni ${labels[svc]} anahtarı`}
                  placeholder={svc === "microsoft" ? "KEY1@westeurope" : `${labels[svc]} API anahtarı`}
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  autoComplete="off"
                  maxLength={4096}
                  disabled={busy}
                  autoFocus
                  style={{ flex: "1 1 auto", minWidth: 0, height: 26, padding: "2px 7px", fontSize: "calc(11.5px * var(--font-scale))" }}
                />
                <button
                  type="button"
                  disabled={busy}
                  aria-label={showInput ? "Girilen anahtarı gizle" : "Girilen anahtarı göster"}
                  title={showInput ? "Gizle" : "Göster"}
                  onClick={() => setShowInput((v) => !v)}
                >
                  {showInput ? <EyeOff size={13} aria-hidden="true" /> : <Eye size={13} aria-hidden="true" />}
                </button>
                <button
                  type="submit"
                  className="release-primary"
                  disabled={busy || !token.trim()}
                  aria-label="Anahtarı kaydet"
                  title="Anahtarı kaydet"
                >
                  <Check size={13} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  disabled={busy}
                  aria-label="Düzenlemeyi iptal et"
                  title="İptal"
                  onClick={() => {
                    setEditing(null);
                    setToken("");
                    setShowInput(false);
                  }}
                >
                  <X size={13} aria-hidden="true" />
                </button>
              </form>
            )}
          </div>
        );
      })}
      {message && <FeedbackNotice as="span" role="status">{message}</FeedbackNotice>}
      {error && <FeedbackNotice as="span" role="alert">{error}</FeedbackNotice>}
    </div>
  );
}
