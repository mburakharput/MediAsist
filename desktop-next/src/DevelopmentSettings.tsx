import { FeedbackNotice } from "./FeedbackNotice";
import { useState } from "react";
import {
  loadDevelopmentPreferences,
  migrateDevelopmentLegacyUserdata,
  saveDevelopmentDpapiToken,
  saveDevelopmentPreferences,
  type AppPreferencesDto,
  type SettingsSummaryDto,
} from "./services/native";

interface Props {
  onPreferencesChange?: (preferences: AppPreferencesDto) => void;
}

export default function DevelopmentSettings({ onPreferencesChange }: Props) {
  const [summary, setSummary] = useState<SettingsSummaryDto>();
  const [theme, setTheme] = useState("Açık");
  const [windowMode, setWindowMode] = useState("Kompakt");
  const [startPage, setStartPage] = useState("İsimlendirme");
  const [uiFontSize, setUiFontSize] = useState("Normal");
  const [mkvBackup, setMkvBackup] = useState(false);
  const [recursive, setRecursive] = useState(true);
  const [tmdbInput, setTmdbInput] = useState("");
  const [status, setStatus] = useState<string>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  function extractError(err: unknown, fallback: string): string {
    return typeof err === "object" && err !== null && "message" in err
      ? String((err as { message: unknown }).message)
      : fallback;
  }

  async function handleLoad() {
    setBusy(true);
    setError(undefined);
    setStatus(undefined);
    try {
      const loaded = await loadDevelopmentPreferences();
      setSummary(loaded);
      setTheme(loaded.preferences.theme);
      setWindowMode(loaded.preferences.window);
      setStartPage(loaded.preferences.start_page);
      setUiFontSize(loaded.preferences.ui_font_size);
      setMkvBackup(loaded.preferences.mkv_backup);
      setRecursive(loaded.preferences.recursive);
      onPreferencesChange?.(loaded.preferences);
    } catch (err) {
      setError(extractError(err, "Ayarlar okunamadı."));
    } finally {
      setBusy(false);
    }
  }

  async function handleSave() {
    setBusy(true);
    setError(undefined);
    setStatus(undefined);
    try {
      const saved = await saveDevelopmentPreferences({
        theme,
        window: windowMode,
        start_page: startPage,
        ui_font_size: uiFontSize,
        mkv_backup: mkvBackup,
        recursive,
      });
      setSummary((prev) => (prev ? { ...prev, preferences: saved } : prev));
      setStatus(`Ayarlar kaydedildi · Tema: ${saved.theme} · Yazı boyutu: ${saved.ui_font_size}`);
      onPreferencesChange?.(saved);
    } catch (err) {
      setError(extractError(err, "Ayarlar kaydedilemedi."));
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveToken() {
    if (!tmdbInput.trim()) return;
    setBusy(true);
    setError(undefined);
    setStatus(undefined);
    try {
      await saveDevelopmentDpapiToken("tmdb", tmdbInput);
      setTmdbInput("");
      setStatus("TMDB anahtarı Windows DPAPI ile şifrelenerek kaydedildi.");
      setSummary((prev) => (prev ? { ...prev, hasTmdbToken: true } : prev));
    } catch (err) {
      setError(extractError(err, "DPAPI anahtarı kaydedilemedi."));
    } finally {
      setBusy(false);
    }
  }

  async function handleMigrateLegacy() {
    setBusy(true);
    setError(undefined);
    setStatus(undefined);
    try {
      const count = await migrateDevelopmentLegacyUserdata();
      setStatus(`Eski kullanıcı verisi aktarıldı (${count} yeni dosya, üzerine yazmadan).`);
    } catch (err) {
      setError(extractError(err, "Eski veri aktarımı başarısız oldu."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="dev-panel" aria-labelledby="settings-section-title">
      <h2 id="settings-section-title">Ayarlar, DPAPI ve İmzalı Güncelleme</h2>
      <div className="action-row">
        <button type="button" onClick={handleLoad} disabled={busy}>
          Ayarları yükle
        </button>
        <button type="button" onClick={handleSave} disabled={busy}>
          Ayarları kaydet
        </button>
        <button type="button" onClick={handleMigrateLegacy} disabled={busy}>
          Eski verileri içe aktar
        </button>
      </div>

      <div className="settings-grid">
        <label htmlFor="pref-theme">
          Tema{" "}
          <select id="pref-theme" value={theme} onChange={(e) => setTheme(e.target.value)} disabled={busy}>
            <option value="Açık">Açık</option>
            <option value="Koyu">Koyu</option>
          </select>
        </label>{" "}
        <label htmlFor="pref-window">
          Pencere düzeni{" "}
          <select id="pref-window" value={windowMode} onChange={(e) => setWindowMode(e.target.value)} disabled={busy}>
            <option value="Kompakt">Kompakt</option>
            <option value="Geniş">Geniş</option>
            <option value="Son boyutu hatırla">Son boyutu hatırla</option>
          </select>
        </label>{" "}
        <label htmlFor="pref-font">
          Yazı boyutu{" "}
          <select id="pref-font" value={uiFontSize} onChange={(e) => setUiFontSize(e.target.value)} disabled={busy}>
            <option value="Küçük">Küçük</option>
            <option value="Normal">Normal</option>
            <option value="Büyük">Büyük</option>
          </select>
        </label>{" "}
        <label htmlFor="pref-start-page">
          Başlangıç sayfası{" "}
          <select id="pref-start-page" value={startPage} onChange={(e) => setStartPage(e.target.value)} disabled={busy}>
            <option value="İsimlendirme">İsimlendirme</option>
            <option value="Arşiv Düzenleyici">Arşiv Düzenleyici</option>
            <option value="Altyazı Stüdyosu">Altyazı Stüdyosu</option>
            <option value="MKV Merkezi">MKV Merkezi</option>
            <option value="İşlem Merkezi">İşlem Merkezi</option>
            <option value="Kurtarma Merkezi">Kurtarma Merkezi</option>
          </select>
        </label>{" "}
        <label htmlFor="pref-mkv-backup">
          <input
            id="pref-mkv-backup"
            type="checkbox"
            checked={mkvBackup}
            onChange={(e) => setMkvBackup(e.target.checked)}
            disabled={busy}
          />{" "}
          MKV yedeğini koru
        </label>{" "}
        <label htmlFor="pref-recursive">
          <input
            id="pref-recursive"
            type="checkbox"
            checked={recursive}
            onChange={(e) => setRecursive(e.target.checked)}
            disabled={busy}
          />{" "}
          Alt klasörleri tara
        </label>
      </div>

      <div className="action-row">
        <label htmlFor="dpapi-tmdb-token">TMDB Anahtarı (DPAPI)</label>{" "}
        <input
          id="dpapi-tmdb-token"
          type="password"
          value={tmdbInput}
          onChange={(e) => setTmdbInput(e.target.value)}
          disabled={busy}
          placeholder="Düz metin kaydedilmez"
        />{" "}
        <button type="button" onClick={handleSaveToken} disabled={busy || !tmdbInput.trim()}>
          DPAPI ile şifrele
        </button>
      </div>

      {summary && (
        <p className="trust-summary">
          Ed25519 Güven Kökü: <code>{summary.trustedSigningPublicKey}</code> · Depo:{" "}
          <code>{summary.repository}</code> · Temel Sürüm: {summary.baseVersion} · TMDB:{" "}
          {summary.hasTmdbToken ? "Kayıtlı" : "Yok"}
        </p>
      )}
      {status && <FeedbackNotice role="status">{status}</FeedbackNotice>}
      {error && <FeedbackNotice role="alert">{error}</FeedbackNotice>}
    </section>
  );
}
