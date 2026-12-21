import { FeedbackNotice } from "./FeedbackNotice";
import { useState } from "react";
import {
  Archive,
  CheckCircle2,
  Clapperboard,
  FileCheck2,
  FileText,
  Film,
  FolderSearch,
  Globe,
  PackagePlus,
  Play,
  RefreshCw,
  ShieldCheck,
  SpellCheck,
} from "lucide-react";
import {
  diagnoseWordSubtitleConnection,
  installReleaseComponentZip,
  scanReleaseComponents,
  type MediaComponentsSummary,
  type WordDiagnosisDto,
} from "./services/native";

interface ComponentMeta {
  title: string;
  version: string;
  desc: string;
  iconClass: string;
  icon: "ffmpeg" | "mkv" | "7zip";
}

function getGroupMeta(groupKey: string): ComponentMeta {
  const lower = groupKey.toLowerCase();
  if (lower.includes("ffmpeg")) {
    return {
      title: "FFmpeg & FFprobe",
      version: "v9.0.2",
      desc: "Video/ses teknik inceleme, önizleme ve ses dalga formu",
      iconClass: "comp-ic-teal",
      icon: "ffmpeg",
    };
  }
  if (lower.includes("mkv")) {
    return {
      title: "MKVToolNix",
      version: "v103.0",
      desc: "MKV parça analizi, gömme, ayıklama ve güvenli remux",
      iconClass: "comp-ic-purple",
      icon: "mkv",
    };
  }
  return {
    title: "7-Zip (RAR Desteği)",
    version: "v26.06",
    desc: "ZIP ve RAR arşivlerinin güvenli açılması ve envanteri",
    iconClass: "comp-ic-amber",
    icon: "7zip",
  };
}

function renderGroupIcon(icon: ComponentMeta["icon"]) {
  if (icon === "ffmpeg") return <Clapperboard size={17} aria-hidden="true" />;
  if (icon === "mkv") return <Film size={17} aria-hidden="true" />;
  return <Archive size={17} aria-hidden="true" />;
}

export default function ReleaseComponents() {
  const [summary, setSummary] = useState<MediaComponentsSummary>();
  const [wordDiag, setWordDiag] = useState<WordDiagnosisDto>();
  const [selectedGroup, setSelectedGroup] = useState<"ffmpeg" | "mkvtoolnix" | "7zip">("ffmpeg");
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  function extractError(cause: unknown): string {
    return typeof cause === "object" && cause !== null && "message" in cause
      ? String((cause as { message: unknown }).message)
      : "Bileşen işlemi başarısız.";
  }

  async function handleScan(includeSystem: boolean, preserveStatus = false) {
    setBusy(true);
    setError("");
    if (!preserveStatus) {
      setStatus(
        includeSystem
          ? "Sistem ve yönetilen medya bileşenleri (FFmpeg, MKVToolNix, 7-Zip, VLC) taranıyor…"
          : "MediAsist yönetilen bileşen klasörü taranıyor…",
      );
    }
    try {
      const next = await scanReleaseComponents(includeSystem);
      setSummary(next);
      if (!preserveStatus) {
        setStatus(
          includeSystem
            ? next.allCompatible
              ? "Tüm medya bileşenleri (FFmpeg, MKVToolNix, 7-Zip) uyumlu ve hazır."
              : "Sistem ve yönetilen bileşenler denetlendi; eksik/uyumsuz grupları aşağıdan inceleyin."
            : "Yalnızca MediAsist yönetilen bileşen klasörü (%LOCALAPPDATA%\\MediAsist\\components) tarandı.",
        );
      }
    } catch (cause) {
      setError(extractError(cause));
    } finally {
      setBusy(false);
    }
  }

  async function handleWordTest() {
    setBusy(true);
    setError("");
    setStatus("Microsoft Word Türkçe denetimi test ediliyor…");
    try {
      const diag = await diagnoseWordSubtitleConnection();
      setWordDiag(diag);
      setStatus(`${diag.status} — ${diag.detail}`);
    } catch (cause) {
      setError(extractError(cause));
    } finally {
      setBusy(false);
    }
  }

  async function handleInstallZip() {
    setBusy(true);
    setError("");
    setStatus(`${selectedGroup.toUpperCase()} bileşen paketi doğrulanıyor ve kuruluyor…`);
    try {
      const installed = await installReleaseComponentZip(selectedGroup, approved);
      setApproved(false);
      setStatus(
        `${installed.component} (${installed.version}) doğrulanarak kuruldu: ${installed.directory}`,
      );
      await handleScan(true, true);
    } catch (cause) {
      setError(extractError(cause));
    } finally {
      setBusy(false);
    }
  }

  const groups = summary?.groups ?? [
    { group: "ffmpeg", status: "Tarama bekleniyor", tools: [] },
    { group: "mkvtoolnix", status: "Tarama bekleniyor", tools: [] },
    { group: "7zip", status: "Tarama bekleniyor", tools: [] },
  ];

  const readyCount =
    groups.filter((g) => g.status === "compatible").length +
    (summary?.nativePlayer?.available ? 1 : 0) +
    (wordDiag?.available && wordDiag.turkishProofing ? 1 : 0);

  return (
    <div className="release-components comp-shell">
      <div className="comp-topbar workspace-page-actions">
        <div className="comp-topbar-left">
          <button type="button" className="release-primary" disabled={busy} onClick={() => void handleScan(true)}>
            <FolderSearch size={14} aria-hidden="true" /> Sistem araçlarını da denetle
          </button>
          <button type="button" disabled={busy} onClick={() => void handleScan(false)}>
            <RefreshCw size={14} aria-hidden="true" /> Yönetilen bileşenleri tara
          </button>
          <button type="button" disabled={busy} onClick={() => void handleWordTest()}>
            <FileCheck2 size={14} aria-hidden="true" /> İsteğe bağlı Word testi
          </button>
        </div>
        <div className="comp-topbar-right">
          {summary ? (
            <span className={readyCount >= 3 ? "comp-pill is-ok" : "comp-pill is-warn"}>
              <CheckCircle2 size={13} aria-hidden="true" /> {readyCount}/5 Bileşen Hazır
            </span>
          ) : (
            <span className="comp-pill is-muted">Tarama bekleniyor</span>
          )}
        </div>
      </div>

      {wordDiag && (
        <FeedbackNotice role="status" className="comp-status-line">
          Word COM: <strong>{wordDiag.status}</strong> ({wordDiag.turkishProofing ? "Türkçe sözlük etkin" : "Türkçe sözlük yok"}) — {wordDiag.detail}
        </FeedbackNotice>
      )}
      {error && <FeedbackNotice role="alert" className="status-banner-error">{error}</FeedbackNotice>}
      {!error && status && <FeedbackNotice role="status" tone={busy ? "progress" : undefined} className="comp-status-line">{status}</FeedbackNotice>}

      <div className="comp-split">
        <section className="comp-panel" aria-label="Medya bileşen durumu">
          <div className="comp-panel-head">
            <h2>Medya Araçları &amp; Entegrasyonlar</h2>
            <span className="comp-pill is-muted">7 bileşen</span>
          </div>
          <div className="comp-rows">
            {groups.map((grp) => {
              const meta = getGroupMeta(grp.group);
              const isOk = grp.status === "compatible";
              const isPending = grp.status === "Tarama bekleniyor";
              const toolDetail = grp.tools.length > 0
                ? grp.tools.map((t) => `${t.name}: ${t.present ? (t.origin ?? "bulundu") : "eksik"}`).join(" · ")
                : "";
              return (
                <div className="comp-row" key={`row-${grp.group}`}>
                  <div className={`comp-ic-box ${meta.iconClass}`}>
                    {renderGroupIcon(meta.icon)}
                  </div>
                  <div className="comp-row-info">
                    <div className="comp-row-title">
                      <strong>{meta.title}</strong>
                      <span className="comp-ver">· {meta.version}</span>
                    </div>
                    <div className="comp-row-sub">{meta.desc}</div>
                    {toolDetail && <div className="comp-row-path">{toolDetail}</div>}
                  </div>
                  <span className={`comp-pill ${isOk ? "is-ok" : isPending ? "is-muted" : "is-warn"}`}>
                    {isOk ? "Hazır" : grp.status === "missing" ? "Eksik" : grp.status}
                  </span>
                </div>
              );
            })}

            <div className="comp-row">
              <div className="comp-ic-box comp-ic-orange">
                <Play size={17} aria-hidden="true" />
              </div>
              <div className="comp-row-info">
                <div className="comp-row-title">
                  <strong>{summary?.nativePlayer?.engine ?? "VLC (libVLC x64 · Gömülü Oynatıcı)"}</strong>
                </div>
                <div className="comp-row-sub">
                  {summary?.nativePlayer
                    ? summary.nativePlayer.available
                      ? "Altyazı Stüdyosu gömülü anlık video oynatıcı hazır"
                      : summary.nativePlayer.detail
                    : "Altyazı Stüdyosu gömülü video oynatıcı motoru"}
                </div>
                {summary?.nativePlayer?.path && (
                  <div className="comp-row-path">{summary.nativePlayer.path}</div>
                )}
              </div>
              <span
                className={`comp-pill ${
                  summary?.nativePlayer
                    ? summary.nativePlayer.available
                      ? "is-ok"
                      : "is-warn"
                    : "is-muted"
                }`}
              >
                {summary?.nativePlayer
                  ? summary.nativePlayer.available
                    ? "Hazır"
                    : "Kurulu değil"
                  : "Bekliyor"}
              </span>
            </div>

            <div className="comp-row">
              <div className="comp-ic-box comp-ic-blue">
                <FileText size={17} aria-hidden="true" />
              </div>
              <div className="comp-row-info">
                <div className="comp-row-title">
                  <strong>Microsoft Word COM</strong>
                </div>
                <div className="comp-row-sub">
                  {wordDiag
                    ? `${wordDiag.status} (${wordDiag.turkishProofing ? "Türkçe 1055 etkin" : "Türkçe sözlük yok"})`
                    : "İsteğe bağlı Word yazım denetimi bağlantısı"}
                </div>
              </div>
              <span
                className={`comp-pill ${
                  wordDiag
                    ? wordDiag.available && wordDiag.turkishProofing
                      ? "is-ok"
                      : "is-warn"
                    : "is-muted"
                }`}
              >
                {wordDiag ? (wordDiag.available && wordDiag.turkishProofing ? "Hazır" : "Kontrol") : "İsteğe bağlı"}
              </span>
            </div>

            <div className="comp-row">
              <div className="comp-ic-box comp-ic-teal">
                <SpellCheck size={17} aria-hidden="true" />
              </div>
              <div className="comp-row-info">
                <div className="comp-row-title">
                  <strong>Dahili Türkçe Yazım &amp; Denetim Motoru</strong>
                  <span className="comp-ver">· Yerleşik</span>
                </div>
                <div className="comp-row-sub">
                  Çevrimdışı TDK kuralları, noktalama, zamanlama ve okuma hızı denetimi
                </div>
              </div>
              <span className="comp-pill is-ok">Hazır</span>
            </div>

            <div className="comp-row">
              <div className="comp-ic-box comp-ic-purple">
                <Globe size={17} aria-hidden="true" />
              </div>
              <div className="comp-row-info">
                <div className="comp-row-title">
                  <strong>Çevrimiçi Yapım &amp; Poster Sağlayıcıları</strong>
                  <span className="comp-ver">· TVmaze · IMDb · TMDB</span>
                </div>
                <div className="comp-row-sub">
                  Anahtarsız yapım/poster algılama, otomatik Türkçe özet çevirisi ve IMDb puanı
                </div>
              </div>
              <span className="comp-pill is-ok">Hazır</span>
            </div>
          </div>
        </section>

        <section className="comp-panel" aria-label="Onaylı yerel bileşen ZIP kurulumu">
          <div className="comp-panel-head">
            <h2>
              <ShieldCheck size={16} aria-hidden="true" /> SHA-256 Yerel ZIP Kurulumu
            </h2>
          </div>
          <div className="comp-install-body">
            <p className="operation-hint">
              Yalnızca sabitlenmiş SHA-256 özetleriyle eşleşen resmî bileşen arşivleri{" "}
              <code>%LOCALAPPDATA%\MediAsist\components</code> altına yerleştirilir; mevcut sistem klasörlerine veya
              PATH/kayıt defterine dokunulmaz.
            </p>
            <label className="comp-field">
              Bileşen grubu
              <select
                aria-label="Kurulacak bileşen grubu"
                value={selectedGroup}
                disabled={busy}
                onChange={(e) => setSelectedGroup(e.target.value as "ffmpeg" | "mkvtoolnix" | "7zip")}
              >
                <option value="ffmpeg">FFmpeg &amp; FFprobe (9.0.2)</option>
                <option value="mkvtoolnix">MKVToolNix (103.0)</option>
                <option value="7zip">7-Zip (26.06)</option>
              </select>
            </label>
            <label className="comp-check">
              <input
                type="checkbox"
                checked={approved}
                disabled={busy}
                onChange={(e) => setApproved(e.target.checked)}
              />{" "}
              SHA-256 doğrulamalı bileşen kurulumunu onaylıyorum
            </label>
            <button
              type="button"
              className="comp-install-btn"
              disabled={busy || !approved}
              onClick={() => void handleInstallZip()}
            >
              <PackagePlus size={15} aria-hidden="true" /> ZIP seç ve kur
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
