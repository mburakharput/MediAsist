import { FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useState, type FormEvent } from "react";
import { Blocks, Check, RefreshCw, RotateCcw, ShieldCheck } from "lucide-react";
import {
  checkReleaseOnlineUpdates,
  downloadReleaseInstaller,
  getReleaseTrustInfo,
  getWindowsContextMenuStatus,
  saveReleasePreferences,
  setWindowsContextMenu,
  verifyReleaseSignedManifest,
  type OnlineUpdateCheckDto,
  type ReleasePreferences,
} from "./services/native";
import ReleaseServiceKeys from "./ReleaseServiceKeys";

const DEFAULT_PINNED_KEY = "89827de7d64c2802ffc7095d3df77d92c0408090e494f02e98c2a58268fac304";

export default function ReleaseSettings({
  preferences,
  onSave,
  focusUpdates = false,
  onOpenComponents,
  buildVersion,
}: {
  preferences: ReleasePreferences;
  onSave: (preferences: ReleasePreferences) => void;
  focusUpdates?: boolean;
  onOpenComponents?: () => void;
  buildVersion?: string;
}) {
  const [draft, setDraft] = useState(preferences);
  useEffect(() => {
    setDraft((prev) => (
      prev.theme === preferences.theme && prev.window === preferences.window
        ? prev
        : { ...prev, theme: preferences.theme, window: preferences.window }
    ));
  }, [preferences.theme, preferences.window]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string>();
  const [error, setError] = useState<string>();
  const [serviceKeyRevision] = useState(0);
  const [pinnedKey, setPinnedKey] = useState(DEFAULT_PINNED_KEY);
  const [repo, setRepo] = useState("—");
  const [trustedVersion, setBaseVersion] = useState<string>();
  const baseVersion = trustedVersion ?? buildVersion ?? "—";
  const [updateResult, setUpdateResult] = useState<OnlineUpdateCheckDto>();
  const [manualReleaseJson, setManualReleaseJson] = useState("");
  const [manualManifest, setManualManifest] = useState("");
  const [manualSig, setManualSig] = useState("");
  const [contextMenuEnabled, setContextMenuEnabled] = useState(false);

  useEffect(() => {
    let active = true;
    getWindowsContextMenuStatus().then((enabled) => {
      if (active) setContextMenuEnabled(Boolean(enabled));
    }).catch(() => { /* optional outside Windows */ });
    return () => { active = false; };
  }, []);

  async function handleToggleContextMenu(next: boolean) {
    setBusy(true);
    setError(undefined);
    try {
      const applied = await setWindowsContextMenu(next);
      setContextMenuEnabled(applied);
      setStatus(applied ? 'Windows sağ tık menüsüne "MediAsist ile Aç" eklendi.' : 'Windows sağ tık menüsünden "MediAsist ile Aç" kaldırıldı.');
    } catch (cause) {
      setError(typeof cause === "object" && cause !== null && "message" in cause ? String(cause.message) : "Sağ tık menüsü güncellenemedi.");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    let active = true;
    getReleaseTrustInfo().then(
      (info) => {
        if (!active) return;
        setPinnedKey(info.trustedSigningPublicKey);
        setRepo(info.repository);
        setBaseVersion(info.baseVersion);
      },
      () => {
        // AppInfo is the fallback version; do not invent a release number.
      },
    );
    return () => {
      active = false;
    };
  }, []);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setStatus(undefined);
    setError(undefined);
    try {
      const saved = await saveReleasePreferences(draft);
      setDraft(saved);
      onSave(saved);
      setStatus("Ayarlar kaydedildi.");
    } catch (cause) {
      setError(
        typeof cause === "object" && cause !== null && "message" in cause
          ? String(cause.message)
          : "Ayarlar kaydedilemedi.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleCheckUpdates() {
    setBusy(true);
    setError(undefined);
    setStatus("İmzalı güncelleme kaydı denetleniyor…");
    try {
      const res = await checkReleaseOnlineUpdates();
      setUpdateResult(res);
      setStatus(res.status);
    } catch (cause) {
      setError(
        typeof cause === "object" && cause !== null && "message" in cause
          ? String(cause.message)
          : "Güncelleme denetimi başarısız.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleDownloadUpdate() {
    const installer = updateResult?.verifiedInstaller;
    if (!installer || busy) return;
    setBusy(true);
    setError(undefined);
    setStatus("İmzalı kurulum paketi yeniden doğrulanıyor ve indiriliyor…");
    try {
      const path = await downloadReleaseInstaller(installer.version, installer.sha256);
      setUpdateResult(undefined);
      setStatus(`Doğrulanmış kurulum kaydedildi: ${path}. MediAsist'i kapatıp bu dosyayı çalıştırabilirsiniz.`);
    } catch (cause) {
      setStatus(undefined);
      setError(typeof cause === "object" && cause !== null && "message" in cause ? String(cause.message) : "Kurulum paketi indirilemedi.");
    } finally { setBusy(false); }
  }

  async function handleVerifyManualManifest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const parsedRel = JSON.parse(manualReleaseJson) as Record<string, unknown>;
      const verified = await verifyReleaseSignedManifest(parsedRel, manualManifest, manualSig);
      setStatus(`Ed25519 imzalı kurulum paketi doğrulandı: ${verified.name} (${verified.version})`);
    } catch (cause) {
      setError(
        typeof cause === "object" && cause !== null && "message" in cause
          ? String(cause.message)
          : "Manifest veya Ed25519 imzası doğrulanamadı.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="dev-panel settings-shell" aria-label="Ayarlar">
      <div className="settings-card-grid">
        <form id="release-settings-form" className="settings-form-contents" onSubmit={save}>
          <div className="settings-card-panel">
            <div className="settings-card-head">
              <h3>Görünüm ve Açılış</h3>
            </div>
            <div className="settings-compact-fields">
              <div className="settings-theme-field">
                <label className="settings-field-caption">
                  Tema
                  <select
                    className="sr-only"
                    value={draft.theme}
                    disabled={busy}
                    onChange={(event) =>
                      setDraft({ ...draft, theme: event.target.value as ReleasePreferences["theme"] })
                    }
                  >
                    <option>Açık</option>
                    <option>Koyu</option>
                  </select>
                </label>
                <div className="settings-theme-seg" role="group" aria-label="Tema seçimi">
                  <button
                    type="button"
                    disabled={busy}
                    aria-pressed={draft.theme === "Açık"}
                    className={draft.theme === "Açık" ? "seg-on" : undefined}
                    onClick={() => setDraft({ ...draft, theme: "Açık" })}
                  >
                    ☀️ Açık
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    aria-pressed={draft.theme === "Koyu"}
                    className={draft.theme === "Koyu" ? "seg-on" : undefined}
                    onClick={() => setDraft({ ...draft, theme: "Koyu" })}
                  >
                    🌙 Koyu
                  </button>
                </div>
              </div>
              <div className="wire-two-col">
                <label>
                  Yazı boyutu
                  <select
                    value={draft.fontSize}
                    disabled={busy}
                    onChange={(event) =>
                      setDraft({ ...draft, fontSize: event.target.value as ReleasePreferences["fontSize"] })
                    }
                  >
                    <option>Küçük</option>
                    <option>Normal</option>
                    <option>Büyük</option>
                  </select>
                </label>
                <label>
                  Pencere düzeni
                  <select
                    value={draft.window ?? "Kompakt"}
                    disabled={busy}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        window: event.target.value as NonNullable<ReleasePreferences["window"]>,
                      })
                    }
                  >
                    <option>Dar</option>
                    <option>Kompakt</option>
                    <option>Geniş</option>
                    <option>Ekranı kapla</option>
                    <option>Son boyutu hatırla</option>
                  </select>
                </label>
              </div>
              <div className="wire-two-col">
                <label>
                  Açılış sayfası
                  <select
                    value={
                      draft.startPage === "İsimlendirme" || draft.startPage === "Arşiv Düzenleyici" || draft.startPage === "Arşiv & İsimlendirme"
                        ? "Arşiv Yöneticisi"
                        : draft.startPage
                    }
                    disabled={busy}
                    onChange={(event) =>
                      setDraft({ ...draft, startPage: event.target.value as ReleasePreferences["startPage"] })
                    }
                  >
                    <option>Arşiv Yöneticisi</option>
                    <option>Altyazı Stüdyosu</option>
                    <option>MKV Merkezi</option>
                    <option>İşlem Merkezi</option>
                    <option>Kurtarma Merkezi</option>
                  </select>
                </label>
                <label>
                  Kaynak arşivler (.zip, .rar)
                  <select
                    aria-label="İşlem bitince kaynak arşivler (.zip, .rar)"
                    value={
                      !(draft.deleteSourceArchives ?? true)
                        ? "keep"
                        : (draft.archiveCleanupMode ?? "permanent") === "recycle"
                          ? "recycle"
                          : "permanent"
                    }
                    disabled={busy}
                    onChange={(e) => {
                      const mode = e.target.value;
                      if (mode === "keep") {
                        setDraft({ ...draft, deleteSourceArchives: false });
                      } else {
                        setDraft({
                          ...draft,
                          deleteSourceArchives: true,
                          archiveCleanupMode: mode as "permanent" | "recycle",
                        });
                      }
                    }}
                  >
                    <option value="keep">Sakla (dokunma)</option>
                    <option value="recycle">Çöp Kutusu'na gönder</option>
                    <option value="permanent">Kalıcı olarak sil</option>
                  </select>
                </label>
              </div>
            </div>
          </div>

          <div className="settings-card-panel">
            <div className="settings-card-head">
              <h3>Sistem, Altyazı ve MKV Tercihleri</h3>
            </div>
            <div className="settings-checkbox-list settings-toggle-list">
              <div className="settings-group-label">Sistem &amp; Tarama</div>
              <label>
                <span className="settings-toggle-text">
                  Sağ tıkta “MediAsist ile Aç”
                  <small>.mkv, .srt, .rar, .zip, klasör</small>
                </span>
                <input
                  type="checkbox"
                  checked={contextMenuEnabled}
                  disabled={busy}
                  onChange={(e) => void handleToggleContextMenu(e.target.checked)}
                />
              </label>
              <label>
                <span>Alt klasörleri tara</span>
                <input
                  type="checkbox"
                  checked={draft.recursive ?? true}
                  disabled={busy}
                  onChange={(e) => setDraft({ ...draft, recursive: e.target.checked })}
                />
              </label>
              <div className="settings-group-label">Altyazı</div>
              <label>
                <span>Önizleme boyutu</span>
                <select
                  aria-label="Altyazı önizleme boyutu"
                  className="settings-inline-select"
                  value={draft.subtitlePreviewSize ?? "Normal"}
                  disabled={busy}
                  onChange={(event) =>
                    setDraft({
                      ...draft,
                      subtitlePreviewSize: event.target.value as NonNullable<
                        ReleasePreferences["subtitlePreviewSize"]
                      >,
                    })
                  }
                >
                  <option>Normal</option>
                  <option>Büyük</option>
                  <option>Çok büyük</option>
                </select>
              </label>
              <label>
                <span>Yüksek kontrastlı önizleme</span>
                <input
                  type="checkbox"
                  checked={draft.subtitlePreviewContrast ?? true}
                  disabled={busy}
                  onChange={(e) => setDraft({ ...draft, subtitlePreviewContrast: e.target.checked })}
                />
              </label>
              <label>
                <span>Dil / SDH etiketlerini koru</span>
                <input
                  type="checkbox"
                  checked={draft.subtitleTags ?? true}
                  disabled={busy}
                  onChange={(e) => setDraft({ ...draft, subtitleTags: e.target.checked })}
                />
              </label>
              <div className="settings-group-label">MKV</div>
              <label>
                <span>Orijinal video yedeğini (.backup) sakla</span>
                <input
                  type="checkbox"
                  checked={draft.mkvBackup ?? false}
                  disabled={busy}
                  onChange={(e) => setDraft({ ...draft, mkvBackup: e.target.checked })}
                />
              </label>
              <label>
                <span>İşlem günlüğü oluştur</span>
                <input
                  type="checkbox"
                  checked={draft.mkvLog ?? true}
                  disabled={busy}
                  onChange={(e) => setDraft({ ...draft, mkvLog: e.target.checked })}
                />
              </label>
            </div>
          </div>
        </form>

        <div className="settings-card-panel">
          <div className="settings-card-head">
            <h3>Servis Anahtarları</h3>
            <span className="settings-pill">DPAPI Şifreli</span>
          </div>
          <ReleaseServiceKeys revision={serviceKeyRevision} />
        </div>

        <div className="settings-card-panel settings-updates-card">
          <div className="settings-card-head">
            <h3><ShieldCheck size={15} /> Güncellemeler &amp; Güvenlik</h3>
            <span className="settings-pill">Ed25519 Güvenli</span>
          </div>
          <div className="settings-key-list">
            <div className="settings-key-row">
              <div>
                <strong>İmzalı Güncellemeler</strong>
                <div className="settings-sub-hint">v{baseVersion} · Ed25519 doğrulanmış</div>
              </div>
              <button type="button" disabled={busy} onClick={() => void handleCheckUpdates()}>
                <RefreshCw size={13} aria-hidden="true" /> Çevrimiçi imzalı güncellemeleri denetle
              </button>
            </div>
            {updateResult?.verifiedInstaller && (
              <FeedbackNotice role="status">
                Doğrulanmış kurulum paketi: <strong>{updateResult.verifiedInstaller.name}</strong> (SHA-256:{" "}
                <code>{updateResult.verifiedInstaller.sha256.slice(0, 16)}…</code>)
                <button type="button" disabled={busy} onClick={() => void handleDownloadUpdate()}>Kurulum paketini indir</button>
              </FeedbackNotice>
            )}
            <details className="settings-trust-details" open={focusUpdates}>
              <summary>
                <ShieldCheck size={14} aria-hidden="true" />
                <strong>İmzalı Güncelleme ve Ed25519 Güven Zinciri</strong>
              </summary>
              <dl className="settings-trust-meta">
                <div><dt>Depo</dt><dd><code>{repo}</code></dd></div>
                <div><dt>Temel sürüm</dt><dd><code>{baseVersion}</code></dd></div>
                <div><dt>Sabit Ed25519 açık anahtarı</dt><dd><code data-testid="release-pinned-ed25519">{pinnedKey}</code></dd></div>
              </dl>
              <form className="settings-trust-form" onSubmit={(e) => void handleVerifyManualManifest(e)}>
                <label>
                  Sürüm JSON{" "}
                  <input
                    value={manualReleaseJson}
                    onChange={(e) => setManualReleaseJson(e.target.value)}
                    placeholder='{"tag_name":"MediAsist-v..."}'
                    disabled={busy}
                  />
                </label>
                <label>
                  İmzalı Manifest{" "}
                  <input
                    value={manualManifest}
                    onChange={(e) => setManualManifest(e.target.value)}
                    placeholder='{"schema":1,"app":"MediAsist",...}'
                    disabled={busy}
                  />
                </label>
                <label>
                  Ed25519 İmza (Hex){" "}
                  <input
                    value={manualSig}
                    onChange={(e) => setManualSig(e.target.value)}
                    placeholder="128 karakter hex"
                    disabled={busy}
                  />
                </label>
                <button type="submit" className="release-primary" disabled={busy || !manualManifest.trim() || !manualSig.trim()}>
                  <ShieldCheck size={14} aria-hidden="true" /> Yerel manifest imzasını doğrula
                </button>
              </form>
            </details>
          </div>

          <div className="settings-action-footer settings-card-footer">
            {(status || error) && (
              <div className="settings-footer-feedback">
                {status && <FeedbackNotice as="span" className="settings-pill" role="status">{status}</FeedbackNotice>}
                {error && <FeedbackNotice as="span" role="alert">{error}</FeedbackNotice>}
              </div>
            )}
            <div className="action-row settings-footer-buttons">
              <button
                type="button"
                disabled={busy}
                title="API anahtarlarını koruyarak görünüm ve işlem tercihlerini varsayılana döndürür."
                onClick={() => {
                  setDraft({
                    theme: "Koyu",
                    fontSize: "Normal",
                    startPage: "Arşiv Yöneticisi",
                    window: "Kompakt",
                    subtitlePreviewSize: "Normal",
                    subtitlePreviewContrast: true,
                    recursive: true,
                    subtitleTags: true,
                    mkvBackup: false,
                    mkvLog: true,
                  });
                  setStatus("Varsayılan tercihler yüklendi. Uygulamak için Ayarları kaydet’e tıklayın.");
                }}
              >
                <RotateCcw size={13} aria-hidden="true" /> Varsayılan tercihleri yükle
              </button>
              {onOpenComponents && (
                <button type="button" disabled={busy} onClick={onOpenComponents}>
                  <Blocks size={13} aria-hidden="true" /> Bileşenleri kontrol et
                </button>
              )}
              <button type="submit" form="release-settings-form" className="release-primary" disabled={busy}>
                <Check size={14} aria-hidden="true" /> Ayarları kaydet
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
