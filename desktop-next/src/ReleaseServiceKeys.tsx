import { FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useState, type FormEvent } from "react";
import { Copy, Eye, EyeOff } from "lucide-react";
import {
  copyReleaseServiceKey, loadReleaseServiceKeys, removeReleaseServiceKey, revealReleaseServiceKey, saveReleaseServiceKey,
  type ReleaseService, type ServiceKeyStatus,
} from "./services/native";

const labels: Record<ReleaseService, string> = {
  tmdb: "TMDB",
  omdb: "OMDb",
  google: "Gemini API",
  opensubtitles: "OpenSubtitles",
  tvdb: "TheTVDB",
  deepl: "DeepL",
};
const statusText = { missing: "Anahtar yok", stored: "Kayıtlı", unreadable: "Anahtar okunamadı" };

export default function ReleaseServiceKeys({ revision }: { revision: number }) {
  const [keys, setKeys] = useState<Partial<Record<ReleaseService, ServiceKeyStatus>>>({});
  const [service, setService] = useState<ReleaseService>("tmdb");
  const [token, setToken] = useState("");
  const [confirmRemoval, setConfirmRemoval] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string>();
  const [error, setError] = useState<string>();
  const [revealed, setRevealed] = useState<Partial<Record<ReleaseService, string>>>({});
  const [showInput, setShowInput] = useState(false);
  const currentStatus = keys[service];

  useEffect(() => {
    let active = true;
    loadReleaseServiceKeys().then((loaded) => {
      if (active) setKeys(loaded);
    }, () => {
      if (active) setError("Servis anahtarlarının durumu okunamadı.");
    });
    return () => { active = false; };
  }, [revision]);

  async function updateKey(remove: boolean) {
    if (!remove && !token.trim()) return;
    setBusy(true);
    setError(undefined);
    setMessage(undefined);
    try {
      const status = remove ? await removeReleaseServiceKey(service) : await saveReleaseServiceKey(service, token);
      setKeys((current) => ({ ...current, [service]: status }));
      setToken("");
      setConfirmRemoval(false);
      setMessage(remove ? `${labels[service]} anahtarı silindi.` : `${labels[service]} anahtarı şifrelenerek kaydedildi.`);
    } catch (cause) {
      setError(typeof cause === "object" && cause !== null && "message" in cause
        ? String(cause.message) : "Anahtar işlemi tamamlanamadı.");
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
      setMessage(`${labels[svc]} anahtarı güvenli biçimde panoya kopyalandı.`);
    } catch (cause) {
      setError(typeof cause === "object" && cause !== null && "message" in cause
        ? String(cause.message) : "Anahtar kopyalanamadı.");
    } finally {
      setBusy(false);
    }
  }

  async function toggleReveal(svc: ReleaseService) {
    if (revealed[svc] !== undefined) {
      setRevealed((cur) => {
        const next = { ...cur };
        delete next[svc];
        return next;
      });
      return;
    }
    setBusy(true);
    setError(undefined);
    try {
      const value = await revealReleaseServiceKey(svc);
      setRevealed((cur) => ({ ...cur, [svc]: value }));
    } catch (cause) {
      setError(typeof cause === "object" && cause !== null && "message" in cause
        ? String(cause.message) : "Anahtar okunamadı.");
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void updateKey(false);
  }

  return (
    <div className="settings-key-list">
      {(["tmdb", "omdb", "google", "opensubtitles", "tvdb", "deepl"] as const).map((svc) => {
        const st = keys[svc];
        const visibleValue = revealed[svc];
        return (
          <div key={svc} className="settings-key-row">
            <div className="service-key-text">
              <strong>{labels[svc]}</strong> ·{" "}
              <span className={st === "stored" ? "settings-key-ok" : "settings-key-muted"}>
                {st === "stored"
                  ? (visibleValue ?? "••••••••••••")
                  : st ? statusText[st] : "Kontrol ediliyor…"}
              </span>
            </div>
            <div className="action-row service-key-actions">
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
                onClick={() => {
                  setService(svc);
                  setToken("");
                  setConfirmRemoval(false);
                }}
              >
                {st === "stored" ? "Seç" : "Ekle"}
              </button>
            </div>
          </div>
        );
      })}
      <form onSubmit={submit} className="action-row settings-service-form">
        <label>Servis
          <select value={service} disabled={busy} onChange={(event) => {
            const val = event.target.value;
            setService(
              val === "omdb"
                ? "omdb"
                : val === "google"
                  ? "google"
                  : val === "opensubtitles"
                    ? "opensubtitles"
                    : val === "tvdb"
                      ? "tvdb"
                      : val === "deepl"
                        ? "deepl"
                        : "tmdb",
            );
            setToken("");
            setConfirmRemoval(false);
            setMessage(undefined);
          }}>
            <option value="tmdb">TMDB</option>
            <option value="omdb">OMDb</option>
            <option value="google">Gemini API</option>
            <option value="opensubtitles">OpenSubtitles</option>
            <option value="tvdb">TheTVDB</option>
            <option value="deepl">DeepL</option>
          </select>
        </label>
        <label>Yeni {labels[service]} anahtarı
          <input type={showInput ? "text" : "password"} value={token} onChange={(event) => setToken(event.target.value)}
            autoComplete="off" maxLength={4096} disabled={busy} />
        </label>
        <button
          type="button"
          disabled={busy}
          aria-label={showInput ? "Girilen anahtarı gizle" : "Girilen anahtarı göster"}
          title={showInput ? "Gizle" : "Göster"}
          onClick={() => setShowInput((v) => !v)}
        >
          {showInput ? <EyeOff size={14} aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />}
        </button>
        <button type="submit" disabled={busy || !token.trim()}>Anahtarı kaydet</button>
        {currentStatus && currentStatus !== "missing" &&
          <button type="button" onClick={() => setConfirmRemoval(true)} disabled={busy}>Anahtarı sil</button>}
      </form>
      {currentStatus && <p className="service-key-status">{labels[service]} · {statusText[currentStatus]}</p>}
      {confirmRemoval && <div className="action-row">
        <p className="service-key-message">{labels[service]} anahtarı bu uygulamadan silinsin mi?</p>
        <button type="button" onClick={() => void updateKey(true)} disabled={busy}>Sil</button>
        <button type="button" onClick={() => setConfirmRemoval(false)} disabled={busy}>Vazgeç</button>
      </div>}
      {message && <FeedbackNotice role="status" className="service-key-message">{message}</FeedbackNotice>}
      {error && <FeedbackNotice role="alert" className="service-key-message">{error}</FeedbackNotice>}
    </div>
  );
}
