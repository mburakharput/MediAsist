import { FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useState, type FormEvent } from "react";
import { Eye, EyeOff, KeyRound, ShieldCheck } from "lucide-react";
import {
  clearTranslationSessionKey,
  loadReleaseServiceKeys,
  revealReleaseServiceKey,
  setTranslationSessionKey,
  type ReleaseService,
  type ServiceKeyStatus,
  type TranslationProviderId,
  type TranslationSessionStatusDto,
} from "./services/native";

const SETTINGS_SERVICE_MAP: Record<TranslationProviderId, ReleaseService> = {
  gemini: "google",
  microsoft_translator: "microsoft",
  deepl: "deepl",
};

const PROVIDER_LABELS: Record<TranslationProviderId, string> = {
  gemini: "Gemini",
  microsoft_translator: "Microsoft Translator",
  deepl: "DeepL",
};

interface Props {
  open: boolean;
  sessionStatus: TranslationSessionStatusDto;
  onClose: () => void;
  onUpdated: (next: TranslationSessionStatusDto, message: string) => void;
}

const GUIDE_URLS: Record<TranslationProviderId, { label: string; url: string }> = {
  gemini: {
    label: "Google AI Studio · Gemini API anahtarı alma rehberi",
    url: "https://ai.google.dev/gemini-api/docs/api-key",
  },
  microsoft_translator: {
    label: "Microsoft Azure · Translator kaynağı ve anahtar rehberi",
    url: "https://learn.microsoft.com/azure/ai-services/translator/create-translator-resource",
  },
  deepl: {
    label: "DeepL API Free (aylık 500.000 karakter ücretsiz)",
    url: "https://www.deepl.com/pro-api",
  },
};

export default function TranslationConnectionModal({
  open,
  sessionStatus,
  onClose,
  onUpdated,
}: Props) {
  const [provider, setProvider] = useState<TranslationProviderId>(
    sessionStatus.provider ?? "gemini",
  );
  // Separate in-memory drafts per provider while dialog is open (`docs/CEVIRI_BAGLANTISI.md`)
  const [geminiDraft, setGeminiDraft] = useState("");
  const [msKeyDraft, setMsKeyDraft] = useState("");
  const [msRegionDraft, setMsRegionDraft] = useState(() => {
    try {
      return window.localStorage.getItem("mediasist.ms_region") ?? "";
    } catch {
      return "";
    }
  });
  const [deeplDraft, setDeeplDraft] = useState("");
  const [showSecret, setShowSecret] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [storedKeys, setStoredKeys] = useState<Partial<Record<ReleaseService, ServiceKeyStatus>>>({});

  useEffect(() => {
    if (!open) return;
    let active = true;
    loadReleaseServiceKeys()
      .then((res) => {
        if (!active) return;
        setStoredKeys(res);
        if (res.microsoft === "stored") {
          void revealReleaseServiceKey("microsoft")
            .then((raw) => {
              if (!active) return;
              const idx = raw.lastIndexOf("@");
              if (idx > 0 && idx < raw.length - 1) {
                const region = raw.slice(idx + 1).trim();
                if (region) setMsRegionDraft((cur) => cur.trim() ? cur : region);
              }
            })
            .catch(() => {});
        }
      })
      .catch(() => {
        // Ignore if unavailable in tests
      });
    return () => {
      active = false;
    };
  }, [open]);

  if (!open) return null;

  const isStoredForSelected = storedKeys[SETTINGS_SERVICE_MAP[provider]] === "stored";

  const currentKey =
    provider === "gemini" ? geminiDraft : provider === "deepl" ? deeplDraft : msKeyDraft;
  const guide = GUIDE_URLS[provider];

  function extractError(err: unknown): string {
    return typeof err === "object" && err !== null && "message" in err
      ? String((err as { message: unknown }).message)
      : String(err);
  }

  async function handleKeepInSession(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      if (provider === "microsoft_translator" && msRegionDraft.trim()) {
        try {
          window.localStorage.setItem("mediasist.ms_region", msRegionDraft.trim());
        } catch {
          // ignore storage errors
        }
      }
      const next = await setTranslationSessionKey(
        provider,
        currentKey,
        provider === "microsoft_translator" ? msRegionDraft : undefined,
      );
      setGeminiDraft("");
      setMsKeyDraft("");
      setDeeplDraft("");
      const providerLabel =
        provider === "gemini"
          ? "Gemini"
          : provider === "deepl"
            ? "DeepL"
            : "Microsoft Translator";
      onUpdated(
        next,
        `${providerLabel} anahtarı yalnız bu oturum için bellekte tutuldu.`,
      );
      onClose();
    } catch (err) {
      setError(extractError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleUseStoredKey(targetProvider: TranslationProviderId) {
    setBusy(true);
    setError(undefined);
    try {
      const raw = await revealReleaseServiceKey(SETTINGS_SERVICE_MAP[targetProvider]);
      let apiKey = raw.trim();
      let region: string | undefined;
      if (targetProvider === "microsoft_translator") {
        const idx = apiKey.lastIndexOf("@");
        if (idx > 0 && idx < apiKey.length - 1) {
          region = apiKey.slice(idx + 1).trim();
          apiKey = apiKey.slice(0, idx).trim();
        } else if (msRegionDraft.trim()) {
          region = msRegionDraft.trim();
        }
        if (region) {
          try {
            window.localStorage.setItem("mediasist.ms_region", region);
          } catch {
            // ignore storage errors
          }
          setMsRegionDraft(region);
        }
      }
      const next = await setTranslationSessionKey(targetProvider, apiKey, region);
      onUpdated(next, `${PROVIDER_LABELS[targetProvider]} anahtarı Ayarlar'dan etkinleştirildi.`);
      onClose();
    } catch (err) {
      setError(extractError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleForget() {
    setBusy(true);
    setError(undefined);
    try {
      const next = await clearTranslationSessionKey();
      setGeminiDraft("");
      setMsKeyDraft("");
      setMsRegionDraft("");
      setDeeplDraft("");
      onUpdated(next, "Oturum çeviri bilgileri bellekten temizlendi.");
      onClose();
    } catch (err) {
      setError(extractError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="studio-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="translation-modal-title"
      onKeyDown={(e) => {
        if (e.key === "Escape" && !busy) {
          e.preventDefault();
          onClose();
        }
      }}
    >
      <div className="studio-modal-card">
        <header className="studio-modal-header">
          <h3 id="translation-modal-title">
            <KeyRound size={18} /> Çeviri Bağlantısı (Yalnız Oturum Belleği)
          </h3>
        </header>

        <p className="studio-modal-notice">
          <ShieldCheck size={16} /> Girilen API anahtarı <strong>yalnız bu uygulama açıkken RAM’de tutulur</strong>;
          diske, ayar dosyalarına, ortam değişkenlerine veya günlüklere asla yazılmaz.
        </p>

        {sessionStatus.active && (
          <FeedbackNotice role="status" className="studio-modal-active">
            Etkin oturum sağlayıcısı:{" "}
            <strong>
              {sessionStatus.provider ? PROVIDER_LABELS[sessionStatus.provider] : "—"}
              {sessionStatus.hasRegion ? " (Bölge tanımlı)" : ""}
            </strong>
          </FeedbackNotice>
        )}

        <form onSubmit={(e) => void handleKeepInSession(e)} className="studio-modal-form">
          <fieldset className="studio-provider-switch" disabled={busy}>
            <legend>Sağlayıcı seçin</legend>
            <label>
              <input
                type="radio"
                name="translationProvider"
                checked={provider === "gemini"}
                onChange={() => {
                  setProvider("gemini");
                  setError(undefined);
                }}
              />{" "}
              Gemini{storedKeys.google === "stored" && <span title="Ayarlarda kayıtlı" style={{ color: "var(--good)", marginLeft: 4 }}>✓</span>}
            </label>
            <label>
              <input
                type="radio"
                name="translationProvider"
                checked={provider === "microsoft_translator"}
                onChange={() => {
                  setProvider("microsoft_translator");
                  setError(undefined);
                }}
              />{" "}
              Microsoft Translator{storedKeys.microsoft === "stored" && <span title="Ayarlarda kayıtlı" style={{ color: "var(--good)", marginLeft: 4 }}>✓</span>}
            </label>
            <label>
              <input
                type="radio"
                name="translationProvider"
                checked={provider === "deepl"}
                onChange={() => {
                  setProvider("deepl");
                  setError(undefined);
                }}
              />{" "}
              DeepL{storedKeys.deepl === "stored" && <span title="Ayarlarda kayıtlı" style={{ color: "var(--good)", marginLeft: 4 }}>✓</span>}
            </label>
          </fieldset>

          {isStoredForSelected && (
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, padding: "6px 10px", borderRadius: 7, border: "1px solid var(--border-subtle)", background: "var(--bg-card-alt)", fontSize: "calc(12px * var(--font-scale))" }}>
              <span><strong>{PROVIDER_LABELS[provider]}</strong> anahtarı Ayarlar'da kayıtlı.</span>
              <button type="button" className="release-primary" disabled={busy} onClick={() => void handleUseStoredKey(provider)}>
                Ayarlardan kullan
              </button>
            </div>
          )}

          <div className="studio-secret-row">
            <label htmlFor="translation-api-key">API Anahtarı</label>
            <div className="action-row">
              <input
                id="translation-api-key"
                type={showSecret ? "text" : "password"}
                autoComplete="off"
                spellCheck={false}
                value={currentKey}
                disabled={busy}
                placeholder={
                  provider === "gemini"
                    ? "AIza..."
                    : provider === "deepl"
                      ? "...:fx (DeepL API Free/Pro)"
                      : "Azure Translator anahtarı"
                }
                onChange={(e) => {
                  if (provider === "gemini") setGeminiDraft(e.target.value);
                  else if (provider === "deepl") setDeeplDraft(e.target.value);
                  else setMsKeyDraft(e.target.value);
                }}
                required
              />
              <button
                type="button"
                disabled={busy}
                onClick={() => setShowSecret((v) => !v)}
                aria-label={showSecret ? "Anahtarı gizle" : "Anahtarı göster"}
              >
                {showSecret ? <EyeOff size={15} /> : <Eye size={15} />}
              </button>
            </div>
          </div>

          {provider === "microsoft_translator" && (
            <div className="studio-secret-row">
              <label htmlFor="translation-ms-region">Azure Bölgesi (isteğe bağlı, ör. westeurope)</label>
              <input
                id="translation-ms-region"
                type="text"
                autoComplete="off"
                spellCheck={false}
                value={msRegionDraft}
                disabled={busy}
                placeholder="westeurope"
                onChange={(e) => setMsRegionDraft(e.target.value)}
              />
            </div>
          )}

          <p className="studio-guide-box">
            Resmî anahtar rehberi: <span>{guide.label}</span> — <code>{guide.url}</code>
          </p>

          {error && <FeedbackNotice role="alert" className="studio-modal-error">{error}</FeedbackNotice>}

          <div className="studio-modal-actions action-row">
            <button type="submit" className="release-primary" disabled={busy || !currentKey.trim()}>
              {sessionStatus.active ? "Değiştir / Bağlan" : "Bağlan"}
            </button>
            {sessionStatus.active && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleForget()}
                style={{ color: "#b91c1c", borderColor: "rgba(185, 28, 28, 0.45)" }}
              >
                Bağlantıyı bitir
              </button>
            )}
            <button type="button" disabled={busy} onClick={onClose}>
              Vazgeç
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
