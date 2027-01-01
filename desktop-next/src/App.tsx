import { FeedbackArea, FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useRef, useState } from "react";
import { listen } from "@tauri-apps/api/event";
import {
  Activity,
  Check,
  FolderSearch,
  Image as ImageIcon,
  Layers3,
  Moon,
  PenLine,
  ShieldCheck,
  Sun,
} from "lucide-react";
import type { AppInfo, ArchiveMediaGroup } from "./types/contracts";
import {
  cancelDevelopmentOperation,
  checkReleaseOnlineUpdates,
  downloadReleaseInstaller,
  getAppInfo,
  getDevelopmentOperations,
  getReleaseTrustInfo,
  loadReleasePreferences,
  normalizeTitle,
  saveReleasePreferences,
  type AppPreferencesDto,
  type OnlineUpdateCheckDto,
  type OperationCenterSnapshot,
  type ReleasePreferences,
} from "./services/native";
import DevelopmentArchive from "./DevelopmentArchive";
import DevelopmentNaming from "./DevelopmentNaming";
import PosterIconPanel from "./PosterIconPanel";
import DevelopmentProviders from "./DevelopmentProviders";
import DevelopmentMedia from "./DevelopmentMedia";
import DevelopmentSubtitles from "./DevelopmentSubtitles";
import DevelopmentRecovery from "./DevelopmentRecovery";
import DevelopmentSettings from "./DevelopmentSettings";
import ReleaseSettings from "./ReleaseSettings";
import ArchiveIntegrity from "./ArchiveIntegrity";
import "./App.css";
import "./ReleaseWorkspace.css";
import ReleaseMkv from "./ReleaseMkv";
import ReleaseOperations, { type ReleaseOperation } from "./ReleaseOperations";
import ReleaseRecovery from "./ReleaseRecovery";
import ReleaseComponents from "./ReleaseComponents";
import brandIcon from "../../tasarim/MediAsist-icon.png";

export type WorkspacePageId =
  | "Genel Bakış"
  | "Arşiv Yöneticisi"
  | "İsimlendirme"
  | "Arşiv Düzenleyici"
  | "Altyazı Stüdyosu"
  | "MKV Merkezi"
  | "İşlem Merkezi"
  | "Kurtarma Merkezi"
  | "Ayarlar"
  | "Bileşenler";

const NAV_ITEMS: Array<{ id: WorkspacePageId; label: string }> = [
  { id: "Genel Bakış", label: "Genel Bakış" },
  { id: "İsimlendirme", label: "İsimlendirme" },
  { id: "Arşiv Düzenleyici", label: "Arşiv Düzenleyici" },
  { id: "Altyazı Stüdyosu", label: "Altyazı Stüdyosu" },
  { id: "MKV Merkezi", label: "MKV Merkezi" },
  { id: "İşlem Merkezi", label: "İşlem Merkezi" },
  { id: "Kurtarma Merkezi", label: "Kurtarma Merkezi" },
  { id: "Ayarlar", label: "Ayarlar" },
];

type NativeState =
  | { kind: "loading" }
  | { kind: "ready"; info: AppInfo }
  | { kind: "error"; message: string };

type DuotoneNavKind =
  | "archive"
  | "subtitles"
  | "mkv"
  | "jobs"
  | "recovery"
  | "settings"
  | "components"
  | "updates";

function DuotoneNavIcon({ kind }: { kind: DuotoneNavKind }) {
  return (
    <svg
      width="22"
      height="22"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      shapeRendering="geometricPrecision"
      aria-hidden="true"
    >
      {kind === "archive" && (
        <>
          <rect className="duo-fill" x="3" y="4" width="6" height="16" rx="1.5" fill="currentColor" fillOpacity="0.16" stroke="none" />
          <path className="duo-fill" d="M14.5 5.2 19 4l2.2 14.5-4.5 1.2z" fill="currentColor" fillOpacity="0.16" stroke="none" />
          <rect x="3" y="4" width="6" height="16" rx="1.5" />
          <rect x="9" y="6" width="5" height="14" rx="1.2" />
          <path d="M14.5 5.2 19 4l2.2 14.5-4.5 1.2z" />
        </>
      )}
      {kind === "subtitles" && (
        <>
          <rect className="duo-fill" x="3" y="5" width="18" height="14" rx="2.5" fill="currentColor" fillOpacity="0.16" stroke="none" />
          <rect x="3" y="5" width="18" height="14" rx="2.5" />
          <path d="M7 10.5h3M13 10.5h4M7 14.5h5M15 14.5h2" />
        </>
      )}
      {kind === "mkv" && (
        <>
          <rect className="duo-fill" x="3" y="4" width="18" height="16" rx="2.5" fill="currentColor" fillOpacity="0.16" stroke="none" />
          <rect x="3" y="4" width="18" height="16" rx="2.5" />
          <path d="M7.5 4v16M16.5 4v16M3 9h4.5M3 15h4.5M16.5 9H21M16.5 15H21" />
          <polygon points="10.5,9.5 14.5,12 10.5,14.5" fill="currentColor" stroke="none" />
        </>
      )}
      {kind === "jobs" && (
        <>
          <path className="duo-fill" d="M4.2 18.5a9.5 9.5 0 1 1 15.6 0Z" fill="currentColor" fillOpacity="0.16" stroke="none" />
          <path d="M4.2 18.5a9.5 9.5 0 1 1 15.6 0" />
          <path d="M12 13.5 16.2 9.3" />
          <circle cx="12" cy="13.5" r="1.4" fill="currentColor" stroke="none" />
        </>
      )}
      {kind === "recovery" && (
        <>
          <path className="duo-fill" d="M12 3 4.5 6.2v5.6c0 4.6 3.1 7.9 7.5 9.2 4.4-1.3 7.5-4.6 7.5-9.2V6.2Z" fill="currentColor" fillOpacity="0.16" stroke="none" />
          <path d="M12 3 4.5 6.2v5.6c0 4.6 3.1 7.9 7.5 9.2 4.4-1.3 7.5-4.6 7.5-9.2V6.2Z" />
          <path d="m9 12.2 2 2 4.2-4.2" />
        </>
      )}
      {kind === "settings" && (
        <>
          <circle className="duo-fill" cx="12" cy="12" r="7.5" fill="currentColor" fillOpacity="0.16" stroke="none" />
          <path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z" />
          <circle cx="12" cy="12" r="3" />
        </>
      )}
      {kind === "components" && (
        <>
          <path className="duo-fill" d="M12 12 3.3 7.3v8.4a2 2 0 0 0 1 1.73l7.7 4.3Z" fill="currentColor" fillOpacity="0.18" stroke="none" />
          <path d="M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z" />
          <path d="M12 22V12" />
          <path d="m3.3 7 7.703 4.734a2 2 0 0 0 1.994 0L20.7 7" />
          <path d="m7.5 4.27 9 5.15" />
        </>
      )}
      {kind === "updates" && (
        <>
          <path className="duo-fill" d="M6.5 16.5h10.8a4.2 4.2 0 0 0 .8-8.3A6.5 6.5 0 0 0 5.3 9.7 3.8 3.8 0 0 0 6.5 16.5Z" fill="currentColor" fillOpacity="0.16" stroke="none" />
          <path d="M12 13v8l-4-4" />
          <path d="m12 21 4-4" />
          <path d="M4.393 15.269A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.436 8.284" />
        </>
      )}
    </svg>
  );
}

function navIcon(id: WorkspacePageId) {
  switch (id) {
    case "Genel Bakış":
      return <Layers3 size={15} aria-hidden="true" />;
    case "Arşiv Yöneticisi":
    case "Arşiv Düzenleyici":
      return <span className="nav-ic-badge nav-ic-amber" aria-hidden="true"><DuotoneNavIcon kind="archive" /></span>;
    case "İsimlendirme":
      return <span className="nav-ic-badge nav-ic-teal" aria-hidden="true"><PenLine size={18} /></span>;
    case "Altyazı Stüdyosu":
      return <span className="nav-ic-badge nav-ic-blue" aria-hidden="true"><DuotoneNavIcon kind="subtitles" /></span>;
    case "MKV Merkezi":
      return <span className="nav-ic-badge nav-ic-purple" aria-hidden="true"><DuotoneNavIcon kind="mkv" /></span>;
    case "İşlem Merkezi":
      return <span className="nav-ic-badge nav-ic-orange" aria-hidden="true"><DuotoneNavIcon kind="jobs" /></span>;
    case "Kurtarma Merkezi":
      return <span className="nav-ic-badge nav-ic-green" aria-hidden="true"><DuotoneNavIcon kind="recovery" /></span>;
    case "Ayarlar":
      return <span className="nav-ic-badge nav-ic-indigo" aria-hidden="true"><DuotoneNavIcon kind="settings" /></span>;
    case "Bileşenler":
      return <span className="nav-ic-badge nav-ic-rose" aria-hidden="true"><DuotoneNavIcon kind="components" /></span>;
  }
}

function extractControlLabel(el: HTMLElement): string {
  const aria = el.getAttribute("aria-label")?.trim();
  if (aria) return aria;
  if (el.id) {
    const forLabel = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
    const text = forLabel?.textContent?.replace(/\s+/g, " ").trim();
    if (text) return text;
  }
  const wrapLabel = el.closest("label");
  if (wrapLabel) {
    const clone = wrapLabel.cloneNode(true) as HTMLElement;
    clone.querySelectorAll("input, select, textarea, button, svg").forEach((n) => n.remove());
    const text = clone.textContent?.replace(/\s+/g, " ").trim();
    if (text) return text;
  }
  return el.getAttribute("title")?.trim() ?? "";
}

function GlobalSelectionFeedback() {
  const [notice, setNotice] = useState<{ seq: number; text: string; tone: "success" | "info" } | null>(null);
  const timerRef = useRef<number | null>(null);
  const seqRef = useRef(0);

  useEffect(() => {
    const onChange = (event: Event) => {
      const target = event.target;
      if (!(target instanceof HTMLElement)) return;
      if (!target.closest(".release-workspace")) return;
      if (target.closest("[role='dialog'], .studio-modal-backdrop")) return;

      let text = "";
      let tone: "success" | "info" = "info";

      if (target instanceof HTMLInputElement && target.type === "checkbox") {
        const label = extractControlLabel(target);
        if (!label || label.length > 48 || /^seç$/i.test(label)) return;
        text = target.checked ? `${label} eklendi.` : `${label} kaldırıldı.`;
        tone = target.checked ? "success" : "info";
      } else if (target instanceof HTMLSelectElement) {
        const valueLabel = target.selectedOptions[0]?.textContent?.replace(/\s+/g, " ").trim() ?? "";
        if (!valueLabel) return;
        const label = extractControlLabel(target);
        text = label && label.length <= 42 ? `${label}: ${valueLabel} seçildi.` : `${valueLabel} seçildi.`;
        tone = "info";
      } else {
        return;
      }

      seqRef.current += 1;
      setNotice({ seq: seqRef.current, text, tone });
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
      timerRef.current = window.setTimeout(() => setNotice(null), 2600);
    };

    document.addEventListener("change", onChange);
    return () => {
      document.removeEventListener("change", onChange);
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  if (!notice) return null;
  return (
    <FeedbackNotice
      key={notice.seq}
      as="div"
      role="status"
      tone={notice.tone}
      dismissLabel="Seçim bilgisini kapat"
      onDismiss={() => setNotice(null)}
    >
      {notice.text}
    </FeedbackNotice>
  );
}

function App() {
  const [nativeState, setNativeState] = useState<NativeState>({ kind: "loading" });
  const production = import.meta.env.MODE === "production";
  const [activePage, setActivePage] = useState<WorkspacePageId>(production ? "Arşiv Yöneticisi" : "Genel Bakış");
  const [theme, setTheme] = useState<"Açık" | "Koyu">("Koyu");
  const [fontScale, setFontScale] = useState<"Küçük" | "Normal" | "Büyük">("Normal");
  const [previewSize, setPreviewSize] = useState("Normal");
  const [previewContrast, setPreviewContrast] = useState(true);
  const [title, setTitle] = useState("");
  const [titleResult, setTitleResult] = useState<{ value: string } | { error: string }>();
  const [normalizing, setNormalizing] = useState(false);
  const [archiveSelection, setArchiveSelection] = useState<ArchiveMediaGroup>();
  const [releaseOperations, setReleaseOperations] = useState<ReleaseOperation[]>([]);
  const [opsSnapshot, setOpsSnapshot] = useState<OperationCenterSnapshot>();
  const [releasePreferences, setReleasePreferences] = useState<ReleasePreferences>();
  const [releasePreferencesError, setReleasePreferencesError] = useState(false);
  const [openUpdatesSection, setOpenUpdatesSection] = useState(false);
  const [archiveSection, setArchiveSection] = useState<"plan" | "inventory" | "integrity" | "poster">("plan");
  const [mkvHandoff, setMkvHandoff] = useState<{ seq: number; source: string }>();
  const [studioHandoff, setStudioHandoff] = useState<{ seq: number; dropId: number; path: string; mkvFileId: number; mkvFileName: string }>();
  const [mkvEmbedReturn, setMkvEmbedReturn] = useState<{ seq: number; fileId: number; path: string }>();
  const navRefs = useRef<Array<HTMLButtonElement | null>>([]);

  async function submitTitle(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setNormalizing(true);
    setTitleResult(undefined);
    try {
      setTitleResult({ value: await normalizeTitle(title) });
    } catch (error) {
      const message =
        typeof error === "object" && error !== null && "message" in error
          ? String(error.message)
          : "Başlık işlenemedi.";
      setTitleResult({ error: message });
    } finally {
      setNormalizing(false);
    }
  }

  async function refreshOperations() {
    try {
      setOpsSnapshot(await getDevelopmentOperations());
    } catch {
      // Operation center may be unavailable in non-debug builds
    }
  }

  async function handleCancelTask(taskId: string) {
    try {
      await cancelDevelopmentOperation(taskId);
      await refreshOperations();
    } catch {
      // Ignore cancellation error
    }
  }

  function handlePreferencesChange(pref: AppPreferencesDto) {
    if (pref.theme === "Açık" || pref.theme === "Koyu") {
      setTheme(pref.theme);
    }
    if (
      pref.ui_font_size === "Küçük" ||
      pref.ui_font_size === "Normal" ||
      pref.ui_font_size === "Büyük"
    ) {
      setFontScale(pref.ui_font_size);
    }
    if (typeof pref.subtitle_preview_size === "string") {
      setPreviewSize(pref.subtitle_preview_size);
    }
    if (typeof pref.subtitle_preview_contrast === "boolean") {
      setPreviewContrast(pref.subtitle_preview_contrast);
    }
  }

  const [dragHover, setDragHover] = useState(false);
  const [updateDialogOpen, setUpdateDialogOpen] = useState(false);
  const [updateBusy, setUpdateBusy] = useState(false);
  const [updateResult, setUpdateResult] = useState<OnlineUpdateCheckDto>();
  const [updateError, setUpdateError] = useState("");
  const [updateDownloading, setUpdateDownloading] = useState(false);
  const [downloadedUpdate, setDownloadedUpdate] = useState("");

  async function runQuickUpdateCheck() {
    setUpdateDialogOpen(true);
    setUpdateBusy(true);
    setUpdateError("");
    setDownloadedUpdate("");
    setUpdateResult(undefined);
    try {
      const res = await checkReleaseOnlineUpdates();
      setUpdateResult(res);
    } catch (cause) {
      setUpdateError(
        typeof cause === "object" && cause !== null && "message" in cause
          ? String(cause.message)
          : "Güncelleme denetimi başarısız.",
      );
    } finally {
      setUpdateBusy(false);
    }
  }
  async function saveQuickUpdate() {
    const installer = updateResult?.verifiedInstaller;
    if (!installer || updateBusy) return;
    setUpdateBusy(true);
    setUpdateDownloading(true);
    setUpdateError("");
    try {
      const path = await downloadReleaseInstaller(installer.version, installer.sha256);
      setDownloadedUpdate(path);
      setUpdateResult(undefined);
    } catch (cause) {
      setUpdateError(typeof cause === "object" && cause !== null && "message" in cause ? String(cause.message) : "Kurulum paketi indirilemedi.");
    } finally { setUpdateDownloading(false); setUpdateBusy(false); }
  }
  const [visitedPages, setVisitedPages] = useState<Set<string>>(() => new Set([activePage]));

  useEffect(() => {
    setVisitedPages((prev) => {
      if (prev.has(activePage)) return prev;
      const next = new Set(prev);
      next.add(activePage);
      return next;
    });
  }, [activePage]);

  useEffect(() => {
    function onPointerDown(event: PointerEvent) {
      const target = event.target as Node | null;
      document.querySelectorAll<HTMLDetailsElement>("details.mkv-tools-menu[open]").forEach((menu) => {
        if (!target || !menu.contains(target)) {
          menu.removeAttribute("open");
        }
      });
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      document.querySelectorAll<HTMLDetailsElement>("details.mkv-tools-menu[open]").forEach((menu) => {
        menu.removeAttribute("open");
      });
    }
    function onClick(event: MouseEvent) {
      const el = event.target as HTMLElement | null;
      const btn = el?.closest(".mkv-tools-popover button");
      const menu = btn?.closest<HTMLDetailsElement>("details.mkv-tools-menu[open]");
      if (menu) {
        window.requestAnimationFrame(() => menu.removeAttribute("open"));
      }
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("click", onClick);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("click", onClick);
    };
  }, []);

  useEffect(() => {
    if (!production) return;
    let mounted = true;
    let unlisten: (() => void) | undefined;
    Promise.resolve(
      listen<boolean>("mediasist-drag-hover", ({ payload }) => {
        if (mounted) setDragHover(Boolean(payload));
      }),
    ).then((fn) => {
      if (mounted) unlisten = fn;
      else fn?.();
    }).catch(() => { /* ignore in non-Tauri environments */ });
    return () => { mounted = false; unlisten?.(); };
  }, [production]);

  useEffect(() => {
    let active = true;
    getAppInfo().then(
      (info) => {
        if (active) setNativeState({ kind: "ready", info });
      },
      (error: unknown) => {
        if (active) setNativeState({ kind: "error", message: String(error) });
      },
    );
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!production) return;
    let active = true;
    loadReleasePreferences().then((loaded) => {
      if (!active) return;
      setReleasePreferences(loaded);
      setTheme(loaded.theme);
      setFontScale(loaded.fontSize);
      if (loaded.subtitlePreviewSize) setPreviewSize(loaded.subtitlePreviewSize);
      if (typeof loaded.subtitlePreviewContrast === "boolean") {
        setPreviewContrast(loaded.subtitlePreviewContrast);
      }
      const mappedStart: WorkspacePageId =
        loaded.startPage === "İsimlendirme" || loaded.startPage === "Arşiv Düzenleyici" || loaded.startPage === "Arşiv & İsimlendirme"
          ? "Arşiv Yöneticisi"
          : loaded.startPage;
      setActivePage((current) => current === "Arşiv Yöneticisi" ? mappedStart : current);
    }, () => {
      if (active) setReleasePreferencesError(true);
    });
    getReleaseTrustInfo().then((info) => {
      if (active && info.openComponentsOnStartup) {
        setActivePage("Bileşenler");
      }
    }, () => {
      // Optional startup CLI flag check
    });
    let unlistenWindowLayout: (() => void) | undefined;
    void import("@tauri-apps/api/event").then(({ listen }) =>
      listen<ReleasePreferences["window"]>("release-window-layout-changed", (event) => {
        if (!active || !event.payload) return;
        setReleasePreferences((prev) => (prev ? { ...prev, window: event.payload } : prev));
      }).then((fn) => {
        if (active) unlistenWindowLayout = fn;
        else fn();
      }),
    ).catch(() => { /* optional outside Tauri */ });
    return () => {
      active = false;
      unlistenWindowLayout?.();
    };
  }, [production]);

  useEffect(() => {
    if (production) return;
    function onGlobalKeyDown(event: KeyboardEvent) {
      if (event.altKey && !event.ctrlKey && !event.metaKey) {
        const idx = Number(event.key) - 1;
        if (idx >= 0 && idx < NAV_ITEMS.length) {
          event.preventDefault();
          setActivePage(NAV_ITEMS[idx].id);
        }
      }
    }
    window.addEventListener("keydown", onGlobalKeyDown);
    return () => window.removeEventListener("keydown", onGlobalKeyDown);
  }, [production]);

  if (production) {
    const modules = ["Arşiv Yöneticisi", "Altyazı Stüdyosu", "MKV Merkezi", "İşlem Merkezi", "Kurtarma Merkezi"] as const;
    const utilities = ["Ayarlar", "Bileşenler"] as const;
    const descriptions: Partial<Record<WorkspacePageId, string>> = {
      "Arşiv Yöneticisi": "Dosyaları profilinize göre adlandırın, dizi/sezon/film klasörlerine taşıyın ve arşiv eksiklerini kontrol edin.",
      "Arşiv Düzenleyici": "Dosyaları dizi, sezon ve film klasörlerine göre düzenleyin; arşiv ve altyazı eksiklerini kontrol edin.",
      "İsimlendirme": "Dosya adlarını profilinize göre topluca düzenleyin ve uygulamadan önce hedefleri kontrol edin.",
      "Altyazı Stüdyosu": "Altyazı metnini ve zamanlamasını düzenleyin, yazım denetimi yapın veya altyazıları videolarla eşleştirin.",
      "MKV Merkezi": "MKV içindeki ses ve altyazı parçalarını inceleyin, gereksiz parçaları kontrollü işlemle temizleyin.",
      "İşlem Merkezi": "Devam eden medya işlemlerini ve canlı sistem kaynaklarını takip edin.",
      "Kurtarma Merkezi": "Yedekleri inceleyin, yarım kalmış işlemleri kontrol edin ve dosya işlemlerini geri alın.",
      "Ayarlar": "Tema, başlangıç menüsü, pencere boyutu ve içe aktarma tercihlerini düzenleyin.",
      "Bileşenler": "Pakete dahil medya araçları, dahili Türkçe denetim ve isteğe bağlı Word bağlantısının durumu.",
    };
    const pageButton = (page: WorkspacePageId) => {
      const isActive = !updateDialogOpen && activePage === page;
      return (
        <button key={page} type="button"
          className={isActive ? "nav-item nav-item-active" : "nav-item"}
          aria-current={isActive ? "page" : undefined}
          aria-label={page}
          onClick={() => {
            setUpdateDialogOpen(false);
            setOpenUpdatesSection(false);
            setActivePage(page);
          }}>
          {navIcon(page)}<span className="nav-item-label">{page}</span>
        </button>
      );
    };
    const handleWorkspaceWheel = (e: React.WheelEvent<HTMLElement>) => {
      if (e.ctrlKey || e.deltaY === 0) return;
      const target = e.target as HTMLElement | null;
      if (!target) return;
      if (target.closest("textarea, select, .studio-modal-card, .quick-update-modal")) return;
      // Allow independently scrollable inner lists/tables to scroll when they have room in the wheel direction
      let node: HTMLElement | null = target;
      while (node && node !== e.currentTarget) {
        if (!node.classList.contains("page-content") && !node.classList.contains("studio-work-scroll")) {
          const style = window.getComputedStyle(node);
          const overflowY = style.overflowY;
          if ((overflowY === "auto" || overflowY === "scroll") && node.scrollHeight > node.clientHeight + 2) {
            const canScrollDown = e.deltaY > 0 && node.scrollTop + node.clientHeight < node.scrollHeight - 1;
            const canScrollUp = e.deltaY < 0 && node.scrollTop > 1;
            if (canScrollDown || canScrollUp) return;
          }
        }
        node = node.parentElement;
      }
      const root = e.currentTarget;
      const studioScroll = root.querySelector<HTMLElement>(".release-studio-page:not([hidden]) .studio-work-scroll");
      if (studioScroll && studioScroll.scrollHeight > studioScroll.clientHeight + 2) {
        studioScroll.scrollTop += e.deltaY;
        return;
      }
      const pageContent = root.querySelector<HTMLElement>(".page-content");
      if (pageContent && pageContent.scrollHeight > pageContent.clientHeight + 2) {
        pageContent.scrollTop += e.deltaY;
        return;
      }
      const videoCol = root.querySelector<HTMLElement>(".release-studio-page:not([hidden]) .studio-video-column");
      if (videoCol && videoCol.scrollHeight > videoCol.clientHeight + 2) {
        videoCol.scrollTop += e.deltaY;
      }
    };
    return (
      <main
        className="desktop-shell compact-workspace release-workspace"
        data-theme={theme}
        data-font-scale={fontScale}
        onWheel={handleWorkspaceWheel}
      >
        {dragHover && (
          <div className="global-drop-overlay" role="status" aria-live="polite">
            <div className="global-drop-modal">
              <strong>Buraya Bırakın</strong>
              <span><strong>{activePage}</strong> içinde doğrudan açılacak (dosya, klasör, ZIP veya RAR).</span>
            </div>
          </div>
        )}
        <aside className="sidebar">
          <div className="brand-lockup">
            <img className="release-brand" src={brandIcon} alt="" />
            <div>
              <span className="brand-name">MediAsist</span>
              <span className="brand-sub">Akıllı Medya Asistanı</span>
            </div>
          </div>
          <nav className="sidebar-nav" aria-label="Ana menü">
            {modules.map(pageButton)}
          </nav>
          <div className="sidebar-rule" />
          <nav className="sidebar-nav release-utilities" aria-label="Uygulama ayarları">
            {utilities.map(pageButton)}
            <button type="button"
              className={updateDialogOpen ? "nav-item nav-item-active" : "nav-item"}
              aria-label="Güncellemeler"
              title="Çevrimiçi imzalı güncellemeleri şimdi denetle."
              onClick={() => void runQuickUpdateCheck()}>
              <span className="nav-ic-badge nav-ic-sky" aria-hidden="true"><DuotoneNavIcon kind="updates" /></span><span className="nav-item-label">Güncellemeler</span>
            </button>
          </nav>
          {nativeState.kind === "ready" && (
            <div className="release-version-row">
              <span className="release-version">v{nativeState.info.buildVersion}</span>
              <div className="sidebar-theme-toggle" role="group" aria-label="Tema seçimi">
                <button
                  type="button"
                  className={theme !== "Koyu" ? "is-active" : undefined}
                  aria-pressed={theme !== "Koyu"}
                  aria-label="Açık tema"
                  title="Açık tema"
                  onClick={() => {
                    const next: ReleasePreferences = {
                      ...(releasePreferences ?? { theme: "Açık", fontSize: "Normal", window: "Kompakt", startPage: "Arşiv Yöneticisi" }),
                      theme: "Açık",
                    };
                    setTheme("Açık");
                    setReleasePreferences(next);
                    void saveReleasePreferences(next).catch(() => { /* keep in-session choice */ });
                  }}
                >
                  <Sun size={13} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className={theme === "Koyu" ? "is-active" : undefined}
                  aria-pressed={theme === "Koyu"}
                  aria-label="Koyu tema"
                  title="Koyu tema"
                  onClick={() => {
                    const next: ReleasePreferences = {
                      ...(releasePreferences ?? { theme: "Koyu", fontSize: "Normal", window: "Kompakt", startPage: "Arşiv Yöneticisi" }),
                      theme: "Koyu",
                    };
                    setTheme("Koyu");
                    setReleasePreferences(next);
                    void saveReleasePreferences(next).catch(() => { /* keep in-session choice */ });
                  }}
                >
                  <Moon size={13} aria-hidden="true" />
                </button>
              </div>
            </div>
          )}
        </aside>
        <section className="workspace" aria-labelledby="page-title">
          <header className="topbar">
            <div className="release-page-heading">
              <span className="release-page-icon">{navIcon(activePage)}</span>
              <div className="release-page-title"><h1 id="page-title">{activePage}</h1>
                {descriptions[activePage] && <p>{descriptions[activePage]}</p>}
              </div>
            </div>
            <FeedbackArea scope={activePage === "Arşiv Yöneticisi" ? `${activePage}:${archiveSection}` : activePage} />
          </header>
          <div className="page-content">
            {nativeState.kind === "loading" && <p role="status">MediAsist başlatılıyor…</p>}
            {nativeState.kind === "error" && <FeedbackNotice role="alert">Masaüstü bağlantısı kurulamadı.</FeedbackNotice>}
            {nativeState.kind === "ready" && visitedPages.has("Arşiv Yöneticisi") && (() => {
              const archiveTabsNav = (
                <nav className="archive-seg-tabs workspace-header-tabs" aria-label="Arşiv bölümleri">
                  <button
                    type="button"
                    aria-label="Adlandırma & Klasörleme"
                    aria-pressed={archiveSection === "plan"}
                    className={archiveSection === "plan" ? "is-active" : undefined}
                    onClick={() => setArchiveSection("plan")}
                  >
                    <PenLine size={13} aria-hidden="true" /> Adlandırma
                  </button>
                  <button
                    type="button"
                    aria-label="Arşiv Envanteri (ZIP / RAR / TVmaze)"
                    aria-pressed={archiveSection === "inventory"}
                    className={archiveSection === "inventory" ? "is-active" : undefined}
                    onClick={() => setArchiveSection("inventory")}
                  >
                    <FolderSearch size={13} aria-hidden="true" /> Envanter
                  </button>
                  <button
                    type="button"
                    aria-label="Poster / Klasör Simgesi"
                    aria-pressed={archiveSection === "poster"}
                    className={archiveSection === "poster" ? "is-active" : undefined}
                    onClick={() => setArchiveSection("poster")}
                  >
                    <ImageIcon size={13} aria-hidden="true" /> Poster
                  </button>
                  <button
                    type="button"
                    aria-label="Dosya Bütünlüğü & Kopyalar"
                    aria-pressed={archiveSection === "integrity"}
                    className={archiveSection === "integrity" ? "is-active" : undefined}
                    onClick={() => setArchiveSection("integrity")}
                  >
                    <ShieldCheck size={13} aria-hidden="true" /> Bütünlük
                  </button>
                </nav>
              );
              return (
                <div className="archive-unified-shell" hidden={activePage !== "Arşiv Yöneticisi"}>
                  <div className="archive-subtabs-bar">{archiveTabsNav}</div>
                  <div hidden={archiveSection !== "plan"}>
                    <DevelopmentNaming
                      filePicker
                      archive
                      unified
                      active={activePage === "Arşiv Yöneticisi" && archiveSection === "plan"}
                      onOpenInMkv={(source) => {
                        if (source) {
                          setMkvHandoff((prev) => ({ seq: (prev?.seq ?? 0) + 1, source }));
                        }
                        setActivePage("MKV Merkezi");
                      }}
                    />
                  </div>
                  <div hidden={archiveSection !== "inventory"}>
                    <DevelopmentArchive
                      release
                      unified
                      active={activePage === "Arşiv Yöneticisi" && archiveSection === "inventory"}
                    />
                  </div>
                  <div hidden={archiveSection !== "integrity"}>
                    {nativeState.kind === "ready" && (
                      <ArchiveIntegrity
                        unified
                        active={activePage === "Arşiv Yöneticisi" && archiveSection === "integrity"}
                        onOperation={(operation) =>
                          setReleaseOperations((current) =>
                            [operation, ...current.filter(({ id }) => id !== operation.id)].slice(0, 100),
                          )
                        }
                      />
                    )}
                  </div>
                  <div hidden={archiveSection !== "poster"}>
                    <PosterIconPanel
                      unified
                      active={activePage === "Arşiv Yöneticisi" && archiveSection === "poster"}
                    />
                  </div>
                </div>
              );
            })()}
            {nativeState.kind === "ready" && visitedPages.has("Altyazı Stüdyosu") && (
              <div className="release-studio-page" hidden={activePage !== "Altyazı Stüdyosu"}>
                <DevelopmentSubtitles
                  filePicker
                  active={activePage === "Altyazı Stüdyosu"}
                  previewSize={previewSize}
                  previewContrast={previewContrast}
                  mkvSubtitleHandoff={studioHandoff}
                  onReturnSubtitleToMkv={(fileId, path) => {
                    setMkvEmbedReturn((prev) => ({ seq: (prev?.seq ?? 0) + 1, fileId, path }));
                    setActivePage("MKV Merkezi");
                  }}
                />
              </div>
            )}
            {activePage === "Bileşenler" && nativeState.kind === "ready" && <ReleaseComponents />}
            <div className="release-mkv-page" hidden={activePage !== "MKV Merkezi"}>
              {nativeState.kind === "ready" && (
                <ReleaseMkv
                  active={activePage === "MKV Merkezi"}
                  defaultKeepBackup={releasePreferences?.mkvBackup ?? false}
                  handoffRequest={mkvHandoff}
                  embedReturnRequest={mkvEmbedReturn}
                  onOpenSubtitleInStudio={(payload) => {
                    setStudioHandoff((prev) => ({ seq: (prev?.seq ?? 0) + 1, ...payload }));
                    setVisitedPages((prev) => {
                      const next = new Set(prev);
                      next.add("Altyazı Stüdyosu");
                      return next;
                    });
                    setActivePage("Altyazı Stüdyosu");
                  }}
                />
              )}
            </div>
            {activePage === "İşlem Merkezi" && <ReleaseOperations operations={releaseOperations}
              onClear={() => setReleaseOperations((current) => current.filter(({ state }) => state === "active"))} />}
            {activePage === "Kurtarma Merkezi" && nativeState.kind === "ready" && <ReleaseRecovery />}
            {activePage === "Ayarlar" && (releasePreferences
              ? <ReleaseSettings
                preferences={releasePreferences}
                buildVersion={nativeState.kind === "ready" ? nativeState.info.buildVersion : undefined}
                focusUpdates={openUpdatesSection}
                onOpenComponents={() => setActivePage("Bileşenler")}
                onSave={(saved) => {
                  setReleasePreferences(saved);
                  setTheme(saved.theme);
                  setFontScale(saved.fontSize);
                  if (saved.subtitlePreviewSize) setPreviewSize(saved.subtitlePreviewSize);
                  if (typeof saved.subtitlePreviewContrast === "boolean") {
                    setPreviewContrast(saved.subtitlePreviewContrast);
                  }
                }} />
              : releasePreferencesError
                ? <FeedbackNotice role="alert">Kullanıcı ayarları okunamadı.</FeedbackNotice>
                : <p role="status">Ayarlar yükleniyor…</p>)}
          </div>
        </section>
        <GlobalSelectionFeedback />
        {updateDialogOpen && (
          <div className="quick-update-backdrop" role="presentation" onClick={() => !updateBusy && setUpdateDialogOpen(false)}>
            <div className="quick-update-modal" role="dialog" aria-modal="true" aria-label="Güncelleme kontrolü" onClick={(e) => e.stopPropagation()}>
              <div className="quick-update-head">
                <strong><ShieldCheck size={16} aria-hidden="true" /> Güncelleme Kontrolü</strong>
                {nativeState.kind === "ready" && <span className="naming-count-pill">v{nativeState.info.buildVersion}</span>}
              </div>
              <div className="quick-update-body">
                {updateBusy && <FeedbackNotice role="status" tone="progress">{updateDownloading ? "İmzalı kurulum paketi doğrulanıyor ve indiriliyor…" : "İmzalı güncellemeler denetleniyor…"}</FeedbackNotice>}
                {!updateBusy && updateError && <FeedbackNotice role="alert" className="status-banner-error">{updateError}</FeedbackNotice>}
                {!updateBusy && downloadedUpdate && <FeedbackNotice role="status" tone="success">Doğrulanmış kurulum kaydedildi: {downloadedUpdate}. MediAsist'i kapatıp dosyayı çalıştırabilirsiniz.</FeedbackNotice>}
                {!updateBusy && updateResult && (
                  <>
                    <FeedbackNotice role="status">{updateResult.status}</FeedbackNotice>
                    {updateResult.verifiedInstaller && (
                      <p className="quick-update-meta">
                        Doğrulanmış kurulum paketi hazır: <strong>{updateResult.verifiedInstaller.version}</strong>
                      </p>
                    )}
                  </>
                )}
              </div>
              <div className="quick-update-actions">
                {updateResult?.verifiedInstaller && <button type="button" disabled={updateBusy} onClick={() => void saveQuickUpdate()}>Kurulum paketini indir</button>}
                <button type="button" disabled={updateBusy} onClick={() => void runQuickUpdateCheck()}>
                  Tekrar denetle
                </button>
                <button type="button" className="release-primary" disabled={updateBusy} onClick={() => setUpdateDialogOpen(false)}>
                  Kapat
                </button>
              </div>
            </div>
          </div>
        )}
      </main>
    );
  }

  const runtimeDescription =
    nativeState.kind === "ready"
      ? `${nativeState.info.appName} ${nativeState.info.buildVersion} · ${nativeState.info.migrationStage}`
      : nativeState.kind === "error"
        ? "Rust bağlantısı kurulamadı."
        : "Rust çalışma bilgisi alınıyor…";

  const showNaming = activePage === "Genel Bakış" || activePage === "İsimlendirme";
  const showArchive = activePage === "Genel Bakış" || activePage === "Arşiv Düzenleyici";
  const showStudio = activePage === "Genel Bakış" || activePage === "Altyazı Stüdyosu";
  const showMedia = activePage === "Genel Bakış" || activePage === "MKV Merkezi";
  const showOpsOnly = activePage === "İşlem Merkezi";
  const showRecovery = activePage === "Genel Bakış" || activePage === "Kurtarma Merkezi";
  const showSettings = activePage === "Genel Bakış" || activePage === "Ayarlar";

  return (
    <main
      className="desktop-shell"
      data-theme={theme}
      data-font-scale={fontScale}
      data-testid="desktop-shell"
    >
      <aside className="sidebar" aria-label="MediAsist">
        <div className="brand-lockup">
          <span className="brand-mark" aria-hidden="true">
            <Layers3 size={19} />
          </span>
          <span className="brand-name">MediAsist</span>
        </div>
        <div className="sidebar-rule" />
        <div className="sidebar-caption">MODÜLLER</div>

        <nav className="sidebar-nav" aria-label="Ana menü">
          {NAV_ITEMS.map((item, idx) => {
            const isCurrent = activePage === item.id;
            return (
              <button
                key={item.id}
                ref={(el) => {
                  navRefs.current[idx] = el;
                }}
                type="button"
                className={isCurrent ? "nav-item nav-item-active" : "nav-item"}
                aria-current={isCurrent ? "page" : undefined}
                onClick={() => setActivePage(item.id)}
                onKeyDown={(e) => {
                  if (e.key === "ArrowDown") {
                    e.preventDefault();
                    const next = (idx + 1) % NAV_ITEMS.length;
                    navRefs.current[next]?.focus();
                  } else if (e.key === "ArrowUp") {
                    e.preventDefault();
                    const prev = (idx - 1 + NAV_ITEMS.length) % NAV_ITEMS.length;
                    navRefs.current[prev]?.focus();
                  }
                }}
              >
                {navIcon(item.id)}
                <span className="nav-item-label">{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="sidebar-bottom">
          <span className="sidebar-caption">MEVCUT UYGULAMA</span>
          <span className="legacy-state">
            <Check size={14} /> Korunuyor
          </span>
        </div>
      </aside>

      <section className="workspace" aria-labelledby="page-title">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>MediAsist</span>
            <span className="crumb-divider">/</span>
            <span data-testid="active-page-breadcrumb">{activePage}</span>
          </div>
          <div className="topbar-controls">
            <button
              type="button"
              className="topbar-chip"
              aria-label="Temayı değiştir"
              onClick={() => setTheme((t) => (t === "Koyu" ? "Açık" : "Koyu"))}
            >
              Tema: {theme}
            </button>
            <select
              aria-label="Hızlı yazı boyutu"
              className="topbar-select"
              value={fontScale}
              onChange={(e) =>
                setFontScale(e.target.value as "Küçük" | "Normal" | "Büyük")
              }
            >
              <option value="Küçük">Küçük</option>
              <option value="Normal">Normal</option>
              <option value="Büyük">Büyük</option>
            </select>
            <span className="environment-tag">
              <Activity size={13} /> YEREL ÖNİZLEME
            </span>
          </div>
          <FeedbackArea scope={activePage} />
        </header>

        <div className="page-content">
          <div className="page-eyebrow">
            <span className="eyebrow-line" /> MASAÜSTÜ UYGULAMASI{" "}
            <span className="eyebrow-separator">·</span> {activePage.toUpperCase()}
          </div>
          <h1 id="page-title">MediAsist</h1>
          <p className="page-intro">
            Rust/Tauri 2 ve React arayüzü, yerel işlem motorlarını güvenli sınırlarla sunar.
          </p>

          {activePage === "Genel Bakış" && (
            <section className="status-list" aria-label="Migration status">
              <div className="status-row">
                <span className="status-icon status-icon-good">
                  <Check size={16} />
                </span>
                <div className="status-copy">
                  <h2>Yerel işlem motoru</h2>
                  <p>
                    Adlandırma, sağlayıcı sorguları ve altyazı denetimi yerel Rust motorunu kullanır.
                  </p>
                </div>
                <span className="status-label status-label-good">RUST</span>
              </div>
              <div className="status-row">
                <span className="status-icon status-icon-active">
                  <Layers3 size={16} />
                </span>
                <div className="status-copy">
                  <h2>Rust/Tauri bağlantısı</h2>
                  <p>{runtimeDescription}</p>
                </div>
                <span
                  className={`status-label ${nativeState.kind === "ready" ? "status-label-active" : ""}`}
                >
                  {nativeState.kind === "ready"
                    ? "BAĞLI"
                    : nativeState.kind === "error"
                      ? "HATA"
                      : "BEKLENİYOR"}
                </span>
              </div>
              <div className="status-row">
                <span className="status-icon status-icon-good">
                  <Activity size={16} />
                </span>
                <div className="status-copy">
                  <h2>Çekirdek modüller ve güvenlik</h2>
                  <p>
                    Adlandırma, Arşiv, MKV, Altyazı Stüdyosu, İşlem/Kurtarma, DPAPI ve Ed25519
                    doğrulandı.
                  </p>
                </div>
                <span className="status-label status-label-good">DOĞRULANDI</span>
              </div>
            </section>
          )}

          {nativeState.kind === "ready" && showNaming && (
            <>
              <form className="dev-panel title-form" onSubmit={submitTitle}>
                <div className="action-row">
                  <label htmlFor="development-title">Başlık</label>{" "}
                  <input
                    id="development-title"
                    value={title}
                    disabled={normalizing}
                    onChange={(event) => setTitle(event.target.value)}
                  />{" "}
                  <button type="submit" disabled={normalizing}>
                    {normalizing ? "İşleniyor…" : "Başlığı normalleştir"}
                  </button>
                </div>
                <FeedbackNotice role="status" tone={titleResult && ("value" in titleResult ? "success" : "error")}>
                  {titleResult &&
                    ("value" in titleResult
                      ? titleResult.value || "Sonuç boş."
                      : titleResult.error)}
                </FeedbackNotice>
              </form>
              <DevelopmentNaming />
            </>
          )}

          {nativeState.kind === "ready" && showArchive && (
            <>
              <DevelopmentArchive onSelect={(group) => setArchiveSelection({ ...group })} />
              <DevelopmentProviders selection={archiveSelection} />
            </>
          )}

          {nativeState.kind === "ready" && showMedia && <DevelopmentMedia />}

          {nativeState.kind === "ready" && showStudio && (
            <DevelopmentSubtitles previewSize={previewSize} previewContrast={previewContrast} />
          )}

          {nativeState.kind === "ready" && showOpsOnly && (
            <section className="dev-panel" aria-label="İşlem merkezi sayfası">
              <div className="panel-header">
                <h2>İşlem Merkezi · Görev Durumu ve İptal</h2>
                <button type="button" onClick={refreshOperations}>
                  Görevleri yenile
                </button>
              </div>
              <p>{opsSnapshot ? opsSnapshot.activeStatus : "Görev günlüğünü görmek için yenileyin."}</p>
              {opsSnapshot && opsSnapshot.activeTaskIds.length > 0 && (
                <div className="action-row">
                  {opsSnapshot.activeTaskIds.map((id) => (
                    <button key={id} type="button" onClick={() => handleCancelTask(id)}>
                      İptal et ({id})
                    </button>
                  ))}
                </div>
              )}
              {opsSnapshot && opsSnapshot.entries.length > 0 && (
                <ul className="ops-log-list">
                  {opsSnapshot.entries.map((entry, idx) => (
                    <li key={`${entry.taskId}-${idx}`}>
                      <strong>[{entry.stateLabel}]</strong> {entry.message}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {nativeState.kind === "ready" && showRecovery && <DevelopmentRecovery />}

          {nativeState.kind === "ready" && showSettings && (
            <DevelopmentSettings onPreferencesChange={handlePreferencesChange} />
          )}

          <aside className="security-note">
            <ShieldCheck size={18} aria-hidden="true" />
            <p>
              <strong>İşlemler yapılandırılan güvenli köklerle sınırlı.</strong> Dosya mutasyonu
              yalnız hazırlanan plan ve doğrulama geçtikten sonra uygulanır.
            </p>
          </aside>

          <footer className="page-footer">
            MediAsist Rust/Tauri 2 kabuğu <span>·</span> Yerel işlem motoru
          </footer>
        </div>
      </section>
    </main>
  );
}

export default App;
