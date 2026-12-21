import { choiceForDecision, productionChoices, type ProductionChoice, type ProductionDecision } from "./productionDetection";
import { countryDisplayName, type ArchiveCountryCategory } from "./archiveCountryFolders";
import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, ExternalLink, FolderKanban, ListOrdered, Search, X } from "lucide-react";
import {
  fetchCandidatePosterPreview, openProductionPage,
  type ProductionPage,
  type CustomNamingProfile,
  type StoredNamingPreset,
  type YearLookupCandidateDto,
} from "./services/native";
import { filenameTitleSlug, formatProductionTitle, titleCaseProductionTitle, type ProductionTitleStyle } from "./productionTitleStyle";

export const NAMING_FIELDS = [
  { id: "title", label: "Yapım adı", example: "Örnek Dizi" },
  { id: "episode", label: "Sezon / Bölüm", example: "S01E01" },
  { id: "episode_title", label: "Bölüm adı", example: "Pilot" },
  { id: "year", label: "Yayın yılı", example: "2024" },
  { id: "resolution", label: "Çözünürlük", example: "1080p" },
  { id: "bit", label: "Bit derinliği", example: "10bit" },
  { id: "source", label: "Kaynak", example: "WEBRip / WEB-DL" },
  { id: "channels", label: "Ses kanalı", example: "2CH / 5.1" },
  { id: "codec", label: "Kodek", example: "x265.HEVC" },
  { id: "group", label: "Yayıncı", example: "PSA / NTb" },
] as const;

export const DEFAULT_SERIES_FIELDS = ["title", "episode", "episode_title", "resolution", "bit", "source", "channels", "codec", "group"];
export const DEFAULT_MOVIE_FIELDS = ["title", "year", "resolution", "bit", "source", "channels", "codec", "group"];

const KNOWN_SOURCE_TYPES = [
  "WEB-DL",
  "WEBRip",
  "BluRay",
  "BDRip",
  "BRRip",
  "Remux",
  "HDRip",
  "HDTV",
  "PDTV",
  "DVDRip",
  "DVD",
  "VODRip",
  "TVRip",
  "SATRip",
  "WEBCap",
  "CAM",
  "HDCAM",
  "TS",
  "HDTS",
  "TC",
  "DVDScr",
  "SCR",
  "R5",
] as const;

function formatYearRangePreview(first?: string, last?: string): string {
  const f = (first ?? "").trim();
  if (f.length !== 4) return "";
  const l = (last ?? "").trim();
  if (l === "–" || l === "—" || l === "-") return `${f} –`;
  return l.length === 4 && l !== f ? `${f}–${l}` : f;
}

type SeasonFolderStyle =
  | "Kompakt Düzen"
  | "Türkçe Klasörleme"
  | "Standart Sezon Düzeni"
  | "Türkçe Sıralı"
  | "Dizi Adı S01"
  | "S01 - Yapım Adı"
  | "Yapım Adı - 1. Sezon";

const SEASON_STYLE_OPTIONS: SeasonFolderStyle[] = [
  "Kompakt Düzen", "Türkçe Klasörleme", "Standart Sezon Düzeni", "Türkçe Sıralı", "Dizi Adı S01",
  "S01 - Yapım Adı", "Yapım Adı - 1. Sezon",
];

function seasonFolderExample(style: SeasonFolderStyle, title: string, season: number, year: string) {
  const padded = String(season).padStart(2, "0");
  const names: Record<SeasonFolderStyle, string> = {
    "Kompakt Düzen": `S${padded}`,
    "Türkçe Klasörleme": `Sezon ${padded}`,
    "Standart Sezon Düzeni": `Season ${padded}`,
    "Türkçe Sıralı": `${season}. Sezon`,
    "Dizi Adı S01": `${title} S${padded}`,
    "S01 - Yapım Adı": `S${padded} - ${title}`,
    "Yapım Adı - 1. Sezon": `${title} - ${season}. Sezon`,
  };
  return year ? `${names[style]} (${year})` : names[style];
}

const CUSTOM_TEMPLATE_TOKENS: { token: string; label: string; seriesOnly?: boolean }[] = [
  { token: "{title}", label: "Ad" },
  { token: "({series_years})", label: "Dizi Yılı", seriesOnly: true },
  { token: "({year})", label: "Yıl" },
  { token: "{season}", label: "S01", seriesOnly: true },
  { token: "Sezon {season_number}", label: "Sezon 01", seriesOnly: true },
  { token: "{season_int}. Sezon", label: "1. Sezon", seriesOnly: true },
  { token: "({season_years})", label: "Sezon Yılı", seriesOnly: true },
  { token: "[{resolution}]", label: "Çözünürlük" },
];

function deriveModularFolderState(draft: CustomNamingProfile) {
  const isCustom = draft.folder === "Özel şablon";
  const isNoFolder = draft.folder === "Klasörleme yok";
  const rootEnabled = isNoFolder
    ? false
    : (draft.includeSeriesFolder ?? draft.folder !== "Sezon Klasörü");
  const rootYear =
    draft.includeRootYear ??
    (draft.folder !== "Film Klasörü (Yılsız)" && draft.folder !== "Mini dizi (Yılsız)");
  const rootRes =
    draft.includeRootResolution ?? (draft.folder === "Film Klasörü + Çözünürlük");
  const seasonEnabled =
    draft.kind === "Film" || isNoFolder
      ? false
      : (draft.includeSeasonFolder ??
        (draft.folder !== "Mini dizi / tek sezon / belgesel" && draft.folder !== "Mini dizi (Yılsız)"));
  const seasonYear = draft.includeSeasonYear ?? true;
  let seasonStyle: SeasonFolderStyle = "Dizi Adı S01";
  if (
    draft.folder === "Kompakt Düzen" ||
    draft.folder === "Türkçe Klasörleme" ||
    draft.folder === "Standart Sezon Düzeni" ||
    draft.folder === "Türkçe Sıralı" ||
    draft.folder === "S01 - Yapım Adı" ||
    draft.folder === "Yapım Adı - 1. Sezon" ||
    draft.folder === "Dizi Adı S01"
  ) {
    seasonStyle = draft.folder;
  } else if (draft.folder === "Özel Arşiv Formatım") {
    seasonStyle = "Dizi Adı S01";
  }
  return { isCustom, rootEnabled, rootYear, rootRes, seasonEnabled, seasonStyle, seasonYear };
}

function buildFolderPreview(
  draft: CustomNamingProfile,
  title: string,
  season: number,
  seasonYear: string,
): string {
  const m = deriveModularFolderState(draft);
  const effectiveTitle = titleCaseProductionTitle(title.trim() || (draft.kind === "Film" ? "Örnek Film" : "Örnek"));
  const fileSlug = filenameTitleSlug(effectiveTitle, draft.separator || ".");
  if (draft.kind === "Film") {
    if (!m.rootEnabled && !m.isCustom) return "Klasör açılmaz (dosyalar yerinde adlandırılır)";
    const filmYear = draft.seriesFirstYear?.trim() || "";
    const fileYearPart = filmYear ? `.${filmYear}` : "";
    if (m.isCustom) {
      return `📁 ${draft.rootTemplate?.trim() || "{title} ({year})"} › 📄 ${fileSlug}${fileYearPart}.mkv`;
    }
    const yr = m.rootYear && filmYear ? ` (${filmYear})` : "";
    const res = m.rootRes ? " [1080p]" : "";
    return `📁 ${effectiveTitle}${yr}${res} › 📄 ${fileSlug}${fileYearPart}.mkv`;
  }
  if (!m.isCustom && !m.rootEnabled && !m.seasonEnabled) {
    return "Klasör açılmaz (dosyalar yerinde adlandırılır)";
  }
  const sYr = formatYearRangePreview(draft.seriesFirstYear, draft.seriesLastYear);
  const parts: string[] = [];
  if (m.isCustom) {
    if (m.rootEnabled && draft.rootTemplate?.trim()) parts.push(`📁 ${draft.rootTemplate.trim()}`);
    if (m.seasonEnabled && draft.seasonTemplate?.trim()) parts.push(`📁 ${draft.seasonTemplate.trim()}`);
  } else {
    if (m.rootEnabled) {
      const yrText = m.rootYear ? (sYr ? ` (${sYr})` : "") : "";
      const resText = m.rootRes ? " [1080p]" : "";
      parts.push(`📁 ${effectiveTitle}${yrText}${resText}`);
    }
    if (m.seasonEnabled) {
      parts.push(`📁 ${seasonFolderExample(m.seasonStyle, effectiveTitle, season, seasonYear)}`);
    }
  }
  parts.push(`📄 ${fileSlug}.S${String(season).padStart(2, "0")}E01.mkv`);
  return parts.join(" › ");
}

interface NamingProfileSidebarProps {
  filePicker: boolean;
  archive: boolean;
  pending: boolean;
  optionsOpen: boolean;
  profile: "seriesCompact" | "movie";
  customProfile?: CustomNamingProfile;
  customDraft: CustomNamingProfile;
  presets: StoredNamingPreset[];
  selectedPresetName?: string;
  presetNameInput: string;
  onToggleOptions: () => void;
  onSelectProfileValue: (value: string) => void;
  onChangeDraft: (draft: CustomNamingProfile) => void;
  onReorderOrToggleFields: (updated: CustomNamingProfile, explicitKind?: boolean) => void;
  autoProduction?: boolean;
  detectedKind?: CustomNamingProfile["kind"];
  productionReview?: {
    source: string;
    decision: ProductionDecision;
    onChoose: (choice: ProductionChoice) => void;
    onShowCandidates: () => void;
  };
  onAutoProduction?: () => void;
  onApplyProfile: () => void;
  onChangePresetName: (name: string) => void;
  onSavePreset: () => void;
  onDeletePreset?: (name: string) => void;
  canAutoFillYears?: boolean;
  onAutoFillYears?: () => void;
  imdbIdInput?: string;
  onChangeImdbId?: (value: string) => void;
  yearCandidates?: YearLookupCandidateDto[];
  previewProductionTitle?: string;
  originalProductionTitle?: string;
  previewSeason?: number;
  matchedShow?: {
    title: string;
    originalTitle?: string;
    turkishTitle?: string;
    years: string;
    countries?: string[];
    posterUrl?: string;
    detail: string;
    overview: string;
    page?: ProductionPage;
  };
  countryFoldersEnabled?: boolean;
  countryCategory?: ArchiveCountryCategory;
  onCountryFoldersEnabled?: (enabled: boolean) => void;
  onCountryCategory?: (category: ArchiveCountryCategory | undefined) => void;
  onSelectYearCandidate?: (candidate: YearLookupCandidateDto) => void;
  missingFields?: string[];
}

function MatchedShowCard({
  show,
  poster,
}: {
  show: NonNullable<NamingProfileSidebarProps["matchedShow"]>;
  poster?: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const hideTimer = useRef<number>(undefined);
  const tooltipId = useId();
  const [tooltip, setTooltip] = useState<{ left: number; width: number; edge: number; above: boolean; maxHeight: number }>();
  const [openError, setOpenError] = useState(false);
  const available = poster && poster !== "loading" && poster !== "none";

  function cancelHide() {
    window.clearTimeout(hideTimer.current);
  }

  useEffect(() => () => window.clearTimeout(hideTimer.current), []);

  function showInfo(element: HTMLElement) {
    cancelHide();
    const anchor = (element.closest(".matched-show-card") as HTMLElement | null) ?? element;
    const bounds = anchor.getBoundingClientRect();
    const width = Math.min(Math.max(Math.round(bounds.width), 296), 340, window.innerWidth - 24);
    const left = Math.max(12, Math.min(bounds.right - width, window.innerWidth - width - 12));
    const spaceAbove = bounds.top - 16;
    const spaceBelow = window.innerHeight - bounds.bottom - 16;
    const above = spaceAbove >= 140 || spaceAbove >= spaceBelow;
    setTooltip({
      left,
      width,
      edge: above ? window.innerHeight - bounds.top + 6 : bounds.bottom + 6,
      above,
      maxHeight: Math.min(220, Math.max(96, above ? spaceAbove : spaceBelow)),
    });
  }

  return (
    <div className="matched-show-card" role="region" aria-label="Eşleşen yapım bilgisi">
      {available ? (
        <>
          <button type="button" className="matched-show-poster-toggle" aria-label="Posteri büyüt"
            aria-haspopup="dialog" onClick={() => { setTooltip(undefined); dialog.current?.showModal(); }}>
            <img className="matched-show-poster" src={poster} alt={`${show.title} posteri`} />
          </button>
          <dialog ref={dialog} className="matched-poster-dialog" aria-label={`${show.title} büyük poster`}
            onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close(); }}>
            <button type="button" className="matched-poster-close" autoFocus
              aria-label="Poster önizlemesini kapat" onClick={() => dialog.current?.close()}>
              <X size={16} aria-hidden="true" />
            </button>
            <img src={poster} alt={`${show.title} büyük posteri`} />
          </dialog>
        </>
      ) : (
        <div className="matched-show-poster matched-show-poster-empty">
          {poster === "loading" ? "…" : "Poster yok"}
        </div>
      )}
      <div className="matched-show-info" tabIndex={0}
        aria-describedby={tooltip ? tooltipId : undefined}
        onMouseEnter={(event) => showInfo(event.currentTarget)}
        onMouseLeave={() => { cancelHide(); setTooltip(undefined); }}
        onFocus={(event) => showInfo(event.currentTarget)}
        onBlur={() => { cancelHide(); setTooltip(undefined); }}
        onKeyDown={(event) => { if (event.key === "Escape") setTooltip(undefined); }}>
        {show.page ? <button type="button" className="matched-show-title-link"
          title={`${show.page.site === "imdb" ? "IMDb" : "TMDB"} sayfasını tarayıcıda aç`}
          aria-label={`${show.title} · ${show.page.site === "imdb" ? "IMDb" : "TMDB"} sayfasını aç`}
          onClick={() => {
            if (!show.page) return;
            setOpenError(false);
            void openProductionPage(show.page).catch(() => setOpenError(true));
          }}><strong>{show.title}</strong><ExternalLink size={12} aria-hidden="true" /></button> : <strong>{show.title}</strong>}
        {openError && <span role="alert" className="matched-show-open-error">Yapım sayfası tarayıcıda açılamadı.</span>}
        {show.originalTitle && <span className="matched-show-original">{show.originalTitle}</span>}
        <span className="matched-show-years">{show.years || "?"}</span>
        {show.countries !== undefined && <span className="matched-show-country">
          Yapım ülkesi · {show.countries.length ? show.countries.map(countryDisplayName).join(", ") : "Bilgi bulunamadı"}
        </span>}
        {show.detail && <span className="matched-show-detail">{show.detail}</span>}
        {show.overview && <p className="matched-show-overview">{show.overview}</p>}
      </div>
      {tooltip && createPortal(
        <div
          id={tooltipId}
          role="tooltip"
          className="matched-show-tooltip"
          data-theme={document.querySelector(".release-workspace")?.getAttribute("data-theme") ?? "Açık"}
          style={{
            left: tooltip.left,
            width: tooltip.width,
            top: tooltip.above ? undefined : tooltip.edge,
            bottom: tooltip.above ? tooltip.edge : undefined,
            maxHeight: tooltip.maxHeight,
            pointerEvents: "none",
          }}>
          <strong>{show.title}{show.years ? ` · ${show.years}` : ""}</strong>
          {show.detail && <p>{show.detail}</p>}
          {show.overview && <p>{show.overview}</p>}
        </div>,
        document.body,
      )}
    </div>
  );
}

export default function NamingProfileSidebar({
  filePicker,
  pending,
  profile,
  customProfile,
  customDraft,
  presets,
  selectedPresetName,
  onSelectProfileValue,
  onChangeDraft,
  onReorderOrToggleFields,
  autoProduction,
  detectedKind,
  productionReview,
  onAutoProduction,
  onDeletePreset,
  countryFoldersEnabled,
  countryCategory,
  onCountryFoldersEnabled,
  onCountryCategory,
  canAutoFillYears,
  onAutoFillYears,
  imdbIdInput = "",
  onChangeImdbId,
  yearCandidates = [],
  matchedShow,
  previewProductionTitle,
  originalProductionTitle,
  previewSeason = 1,
  onSelectYearCandidate,
  missingFields = [],
}: NamingProfileSidebarProps) {
  const [sidebarTab, setSidebarTab] = useState<"folder" | "fields">("folder");
  const productionTitleStyle: ProductionTitleStyle = customDraft.titleStyle ?? "matched";
  const reviewPanelId = useId();
  const reviewKey = productionReview ? JSON.stringify([productionReview.source, productionReview.decision.status, choiceForDecision(productionReview.decision)]) : "";
  const [reviewDraft, setReviewDraft] = useState<{ key: string; choice: ProductionChoice | "" }>();
  const [inlineCandidatesOpen, setInlineCandidatesOpen] = useState(false);
  useEffect(() => {
    setReviewDraft(undefined);
    setInlineCandidatesOpen(false);
  }, [reviewKey]);
  const reviewOpen = Boolean(productionReview && reviewDraft?.key === reviewKey);
  const reviewChoice = reviewOpen ? reviewDraft?.choice ?? "" : "";
  const proposedKind = productionReview?.decision.kind;
  function openProductionReview(kind?: CustomNamingProfile["kind"]) {
    if (!productionReview || pending) return;
    if (!kind && reviewOpen) { setReviewDraft(undefined); return; }
    const suggested = choiceForDecision(productionReview.decision);
    const choice = !kind || kind === proposedKind ? suggested : kind === "Belgesel" || kind === "Animasyon" ? "" : kind;
    setReviewDraft({ key: reviewKey, choice });
  }

  const [countryDraft, setCountryDraft] = useState<string>();
  const [activeTemplateField, setActiveTemplateField] = useState<"root" | "season">("root");
  const folderState = deriveModularFolderState(customDraft);
  const seasonYears = customDraft.seasonYearMap?.[String(previewSeason)];
  const previewSeasonYear = folderState.seasonYear
    ? formatYearRangePreview(seasonYears?.[0] ?? customDraft.seasonFirstYear, seasonYears?.[1] ?? customDraft.seasonLastYear)
    : "";
  const matchedProductionTitle = matchedShow?.title ?? previewProductionTitle ?? (customDraft.kind === "Belgesel" ? "Örnek Belgesel" : customDraft.kind === "Animasyon" ? "Örnek Animasyon"
    : customDraft.kind === "Mini Dizi" ? "Örnek Mini Dizi" : "Örnek Dizi");
  const originalTitle = matchedShow?.originalTitle ?? originalProductionTitle;
  const turkishTitle = matchedShow?.turkishTitle;
  const seasonPreviewTitle = titleCaseProductionTitle(
    formatProductionTitle(matchedProductionTitle, originalTitle, productionTitleStyle, turkishTitle),
  );

  const countryCheckbox = onCountryFoldersEnabled && (
    <label className="folder-opt-chip folder-country-toggle" title="Hedefe ülke klasörü ekler. Ülkeyi öğrenmek için Yapım Bilgisi Bul düğmesini kullanın.">
      <input type="checkbox" checked={Boolean(countryFoldersEnabled)}
        disabled={pending} onChange={(event) => {
          setCountryDraft(undefined);
          onCountryFoldersEnabled(event.target.checked);
        }} />
      Yapım ülkesi
    </label>
  );

  const showSeasonStyle = customDraft.kind !== "Film" && folderState.seasonEnabled && !folderState.isCustom;
  const countryCategoryInput = onCountryFoldersEnabled && countryFoldersEnabled && canAutoFillYears && (
    <input
      className="folder-category-input"
      aria-label="Ülke kodu"
      title="İki harfli ülke kodu girin. Ortak yapım örneği US & UK."
      placeholder="Ülke kodu"
      autoComplete="off"
      spellCheck={false}
      value={countryDraft ?? countryCategory ?? ""}
      disabled={pending}
      onChange={(event) => setCountryDraft(event.currentTarget.value.toUpperCase())}
      onBlur={(event) => {
        if (countryDraft === undefined) return;
        const code = countryDraft.trim().replace(/\s*&\s*/g, " & ");
        const valid = !code || /^[A-Z]{2}(?: & [A-Z]{2})*$/.test(code);
        if (!valid) {
          event.currentTarget.setCustomValidity("Ülke kodunu US, TR veya US & UK biçiminde yazın.");
          event.currentTarget.reportValidity();
          event.currentTarget.setCustomValidity("");
          setCountryDraft(undefined);
          return;
        }
        setCountryDraft(undefined);
        if (code !== (countryCategory ?? "")) onCountryCategory?.(code || undefined);
      }}
      onKeyDown={(event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          event.currentTarget.blur();
        } else if (event.key === "Escape" && countryDraft !== undefined) {
          event.stopPropagation();
          setCountryDraft(undefined);
        }
      }}
    />
  );

  function updateModularFolder(patch: Partial<{
    isCustom: boolean;
    rootEnabled: boolean;
    rootYear: boolean;
    rootRes: boolean;
    seasonEnabled: boolean;
    seasonStyle: SeasonFolderStyle;
    seasonYear: boolean;
  }>) {
    const next = { ...folderState, ...patch };
    let nextFolder: CustomNamingProfile["folder"];
    if (next.isCustom) {
      nextFolder = "Özel şablon";
    } else if (customDraft.kind === "Film") {
      nextFolder = next.rootEnabled ? "Film Klasörü" : "Klasörleme yok";
    } else if (!next.rootEnabled && !next.seasonEnabled) {
      nextFolder = "Klasörleme yok";
    } else {
      nextFolder = next.seasonStyle;
    }
    onReorderOrToggleFields({
      ...customDraft,
      folder: nextFolder,
      includeSeriesFolder: next.rootEnabled,
      includeSeasonFolder: customDraft.kind === "Film" ? false : next.seasonEnabled,
      includeRootYear: next.rootYear,
      includeRootResolution: next.rootRes,
      includeSeasonYear: next.seasonYear,
      ...(next.isCustom && !customDraft.rootTemplate?.trim()
        ? { rootTemplate: customDraft.kind === "Film" ? "{title} ({year})" : "{title}" }
        : {}),
      ...(next.isCustom && customDraft.kind !== "Film" && !customDraft.seasonTemplate?.trim()
        ? { seasonTemplate: "{title} {season}" }
        : {}),
    });
  }

  function insertTemplateToken(token: string) {
    const isSeason = activeTemplateField === "season" && customDraft.kind !== "Film";
    const key = isSeason ? "seasonTemplate" : "rootTemplate";
    const current = (customDraft[key] ?? "").trim();
    const updated = current ? `${current} ${token}` : token;
    onChangeDraft({ ...customDraft, [key]: updated });
  }
  const [hoveredCandidate, setHoveredCandidate] = useState<{
    candidate: YearLookupCandidateDto;
    top: number;
    left: number;
  } | null>(null);
  const [posterCache, setPosterCache] = useState<Record<string, string | "loading" | "none">>({});
  const inFlightPostersRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    const url = matchedShow?.posterUrl;
    if (!url || posterCache[url] || inFlightPostersRef.current.has(url)) return;
    inFlightPostersRef.current.add(url);
    setPosterCache((prev) => ({ ...prev, [url]: "loading" }));
    void fetchCandidatePosterPreview(url)
      .then((dataUrl) => setPosterCache((prev) => ({ ...prev, [url]: dataUrl })))
      .catch(() => setPosterCache((prev) => ({ ...prev, [url]: "none" })))
      .finally(() => inFlightPostersRef.current.delete(url));
  }, [matchedShow?.posterUrl, posterCache]);

  function handleHoverCandidate(candidate: YearLookupCandidateDto, el: HTMLElement) {
    const rect = el.getBoundingClientRect();
    const popoverWidth = 216;
    const popoverHeight = 336;
    const left = Math.max(12, rect.left - popoverWidth - 12);
    const top = Math.min(
      Math.max(12, window.innerHeight - popoverHeight - 12),
      Math.max(12, rect.top - 40),
    );
    setHoveredCandidate({ candidate, top, left });
    const url = candidate.posterUrl;
    if (!url || posterCache[url] || inFlightPostersRef.current.has(url)) return;
    inFlightPostersRef.current.add(url);
    setPosterCache((prev) => ({ ...prev, [url]: "loading" }));
    void fetchCandidatePosterPreview(url)
      .then((dataUrl) => {
        setPosterCache((prev) => ({ ...prev, [url]: dataUrl }));
      })
      .catch(() => {
        setPosterCache((prev) => ({ ...prev, [url]: "none" }));
      })
      .finally(() => {
        inFlightPostersRef.current.delete(url);
      });
  }
  const activeFieldsCount = (customDraft.fields?.length
    ? customDraft.fields
    : (customDraft.kind === "Film" ? DEFAULT_MOVIE_FIELDS : DEFAULT_SERIES_FIELDS)
  ).length;
  const missingFieldCount = (customDraft.fields ?? []).filter(
    (id) => missingFields.includes(id) && !(customDraft.fallbackFields?.[id]?.trim()),
  ).length;

  return (
    <div className={filePicker ? "release-profile-settings" : undefined}>
      {filePicker && (
        <div className="sidebar-kind-head">
        <div className="kind-seg-group" role="group" aria-label="Yapım türü">
          <div className={`kind-seg-pills${onAutoProduction ? " has-auto-production" : ""}`}>
            {onAutoProduction && <button type="button" className={`auto-production-tab${autoProduction ? " is-active" : ""}${productionReview ? " needs-production-review" : ""}`}
              aria-pressed={Boolean(autoProduction)} aria-expanded={productionReview ? reviewOpen : undefined}
              aria-controls={reviewOpen ? reviewPanelId : undefined} disabled={pending}
              onClick={() => productionReview ? openProductionReview() : onAutoProduction()}>
              <span>Otomatik</span>{productionReview && <span className="production-review-badge"><AlertTriangle size={13} aria-hidden="true" /> Türü doğrula</span>}
            </button>}
            {(["Dizi", "Mini Dizi", "Belgesel", "Animasyon", "Film"] as const).map((kindOption) => {
              const isDetected = Boolean(autoProduction && detectedKind === kindOption);
              const isActive = isDetected || (!autoProduction && customDraft.kind === kindOption);
              const isProposed = Boolean(productionReview && proposedKind === kindOption);
              return (
                <button
                  key={kindOption}
                  type="button"
                  disabled={pending}
                  aria-pressed={isActive}
                  className={isProposed ? "is-proposed-production" : isDetected ? "is-active is-detected" : isActive ? "is-active" : undefined}
                  title={isProposed ? "Önerilen tür – doğrulamak veya değiştirmek için tıklayın" : isDetected ? "Otomatik algılanan yapım türü" : undefined}
                  aria-expanded={productionReview ? reviewOpen : undefined}
                  aria-controls={reviewOpen ? reviewPanelId : undefined}
                  onClick={() => {
                    if (productionReview) { openProductionReview(kindOption); return; }
                    if (isActive) return;
                    const nextFields =
                      kindOption === "Film" ? DEFAULT_MOVIE_FIELDS : DEFAULT_SERIES_FIELDS;
                    const rootOn = folderState.rootEnabled || kindOption === "Mini Dizi" || kindOption === "Belgesel" || kindOption === "Animasyon";
                    const seasonOn = kindOption === "Dizi" ? true : false;
                    const nextFolder: CustomNamingProfile["folder"] = folderState.isCustom
                      ? "Özel şablon"
                      : kindOption === "Film"
                        ? (rootOn ? "Film Klasörü" : "Klasörleme yok")
                        : (!rootOn && !seasonOn ? "Klasörleme yok" : folderState.seasonStyle);
                    onReorderOrToggleFields({
                      ...customDraft,
                      kind: kindOption,
                      folder: nextFolder,
                      fields: nextFields,
                      includeSeriesFolder: rootOn,
                      includeSeasonFolder: seasonOn,
                      includeRootYear: folderState.rootYear,
                      includeRootResolution: folderState.rootRes,
                      includeSeasonYear: folderState.seasonYear,
                    }, true);
                  }}
                >
                  {isProposed && <AlertTriangle size={12} aria-hidden="true" />}{kindOption}
                </button>
              );
            })}
          </div>
        </div>
        {productionReview && reviewOpen && (
          <div id={reviewPanelId} className="sidebar-production-review" role="group" aria-label="Yapım türü doğrulama">
            <span className="production-review-title" title={productionReview.source}>
              {productionReview.decision.status === "suggested" ? "Tür doğrulama bekliyor" : productionReview.decision.status === "ambiguous" ? "Çelişkili yapım türü" : "Yapım türü belirsiz"}
            </span>
            <span className="production-review-source" title={productionReview.source}>{productionReview.source.split(/[\\/]/).pop()}</span>
            <span className="production-review-source">{productionReview.decision.detail}</span>
            <select aria-label="Seçili yapımın türü" value={reviewChoice} disabled={pending}
              onChange={event => setReviewDraft({ key: reviewKey, choice: event.target.value as ProductionChoice | "" })}>
              <option value="">Türü seç…</option>
              {productionChoices.map(choice => <option key={choice} value={choice}>{choice}</option>)}
            </select>
            {Boolean(productionReview.decision.candidates?.length) && (
              <button
                type="button"
                disabled={pending}
                aria-expanded={inlineCandidatesOpen}
                onClick={() => setInlineCandidatesOpen((open) => !open)}
              >
                {inlineCandidatesOpen
                  ? `Adayları gizle (${productionReview.decision.candidates?.length})`
                  : `Adayları göster (${productionReview.decision.candidates?.length})`}
              </button>
            )}
            {inlineCandidatesOpen && Boolean(productionReview.decision.candidates?.length) && onSelectYearCandidate && (
              <div
                className="year-candidates-box production-review-candidates"
                role="region"
                aria-label="Yapım adayları"
                onMouseLeave={() => setHoveredCandidate(null)}
              >
                <span className="year-candidates-title">Doğru yapımı seçin:</span>
                <ul className="year-candidates-list">
                  {productionReview.decision.candidates!.map((c) => (
                    <li key={`inline-${c.source}-${c.id}`}>
                      <button
                        type="button"
                        disabled={pending}
                        onMouseEnter={(e) => handleHoverCandidate(c, e.currentTarget)}
                        onFocus={(e) => handleHoverCandidate(c, e.currentTarget)}
                        onBlur={() => setHoveredCandidate(null)}
                        onClick={() => {
                          setHoveredCandidate(null);
                          setInlineCandidatesOpen(false);
                          setReviewDraft(undefined);
                          onSelectYearCandidate(c);
                        }}
                      >
                        <strong>{c.title}</strong> ({c.year || "?"}{c.detail ? ` · ${c.detail}` : ""})
                      </button>
                    </li>
                  ))}
                </ul>
                {hoveredCandidate && (
                  <div
                    className="year-candidate-poster-popover"
                    style={{ top: hoveredCandidate.top, left: hoveredCandidate.left }}
                    role="tooltip"
                  >
                    {(() => {
                      const url = hoveredCandidate.candidate.posterUrl;
                      const state = url ? posterCache[url] : "none";
                      if (state && state !== "loading" && state !== "none") {
                        return (
                          <img
                            className="year-candidate-poster-img"
                            src={state}
                            alt={`${hoveredCandidate.candidate.title} posteri`}
                          />
                        );
                      }
                      return (
                        <div className="year-candidate-poster-placeholder">
                          {state === "loading" ? "Poster yükleniyor…" : "Poster bulunamadı"}
                        </div>
                      );
                    })()}
                    <div className="year-candidate-poster-meta">
                      <strong>{hoveredCandidate.candidate.title}</strong>
                      <span>
                        {hoveredCandidate.candidate.year || "?"}
                        {hoveredCandidate.candidate.detail ? ` · ${hoveredCandidate.candidate.detail}` : ""}
                      </span>
                    </div>
                  </div>
                )}
              </div>
            )}
            <div className="production-review-actions">
              <button type="button" disabled={pending} onClick={() => setReviewDraft(undefined)}>Vazgeç</button>
              <button type="button" className="release-primary" disabled={pending || !reviewChoice} onClick={() => {
                if (reviewChoice) productionReview.onChoose(reviewChoice);
              }}>Türü onayla</button>
            </div>
          </div>
        )}
        </div>
      )}
      {filePicker && (
        <div className="sidebar-seg-head">
          <div className="sidebar-seg-tabs" role="tablist" aria-label="Profil bölümleri">
            <button
              type="button"
              role="tab"
              aria-selected={sidebarTab === "folder"}
              className={sidebarTab === "folder" ? "is-active" : undefined}
              onClick={() => setSidebarTab("folder")}
            >
              <FolderKanban size={13} aria-hidden="true" /> Klasör &amp; Yıl
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={sidebarTab === "fields"}
              className={sidebarTab === "fields" ? "is-active" : undefined}
              onClick={() => setSidebarTab("fields")}
            >
              <ListOrdered size={13} aria-hidden="true" /> Bileşen Sırası ({activeFieldsCount})
              {missingFieldCount > 0 && <span className="sidebar-tab-badge">{missingFieldCount}</span>}
            </button>
          </div>
        </div>
      )}
      {!filePicker && (
        <label className="profile-select-label">
          Profil
          <select
            value={customProfile ? "custom" : profile}
            disabled={pending}
            onChange={(event) => onSelectProfileValue(event.target.value)}
          >
            <option value="seriesCompact">Dizi · Kompakt düzen</option>
            <option value="movie">Film · Klasörleme yok</option>
          </select>
        </label>
      )}
      {filePicker && (
        <aside className="rename-plan naming-options-card" aria-label="Adlandırma seçenekleri">
          <div className="settings-grid">
            <div hidden={sidebarTab !== "folder"} className="sidebar-tab-panel">
            {presets.length > 0 && (
              <label className="profile-select-label">
                Kayıtlı profiller
                <div className="saved-preset-row">
                  <select
                    value={selectedPresetName ? `preset:${selectedPresetName}` : (customProfile ? "custom" : profile)}
                    disabled={pending}
                    onChange={(event) => onSelectProfileValue(event.target.value)}
                  >
                    <option value="custom">Mevcut ayarlar</option>
                    {presets.map((preset) => (
                      <option key={preset.name} value={`preset:${preset.name}`}>★ {preset.name}</option>
                    ))}
                  </select>
                  {onDeletePreset && selectedPresetName && (
                    <button
                      type="button"
                      className="preset-delete-btn"
                      disabled={pending}
                      title={`"${selectedPresetName}" profilini sil`}
                      onClick={() => onDeletePreset(selectedPresetName)}
                    >
                      Sil
                    </button>
                  )}
                </div>
              </label>
            )}
            <div className="folder-builder" aria-label="Klasör yapısı">
              <div className="folder-layers">
                <div className="folder-layer-card">
                  <div className="folder-layer-row">
                    <label className="folder-layer-main">
                      <input
                        type="checkbox"
                        checked={folderState.rootEnabled}
                        disabled={pending}
                        onChange={(e) => updateModularFolder({ rootEnabled: e.target.checked })}
                      />
                      <span>{customDraft.kind === "Film" ? "Film klasörü" : "Dizi klasörü"}</span>
                    </label>
                    {folderState.rootEnabled && !folderState.isCustom && (
                      <div className="folder-layer-opts">
                        <label className="folder-opt-chip">
                          <input
                            type="checkbox"
                            checked={folderState.rootYear}
                            disabled={pending}
                            onChange={(e) => updateModularFolder({ rootYear: e.target.checked })}
                          />
                          Yapım yılı
                        </label>
                        <label className="folder-opt-chip">
                          <input
                            type="checkbox"
                            checked={folderState.rootRes}
                            disabled={pending}
                            onChange={(e) => updateModularFolder({ rootRes: e.target.checked })}
                          />
                          Çözünürlük
                        </label>
                      </div>
                    )}
                  </div>
                </div>

                {customDraft.kind !== "Film" && (
                  <div className="folder-layer-card">
                    <div className="folder-layer-row">
                      <label className="folder-layer-main">
                        <input
                          type="checkbox"
                          checked={folderState.seasonEnabled}
                          disabled={pending}
                          onChange={(e) => updateModularFolder({ seasonEnabled: e.target.checked })}
                        />
                        <span>Sezon klasörü</span>
                      </label>
                      {folderState.seasonEnabled && !folderState.isCustom && (
                        <label className="folder-opt-chip">
                          <input
                            type="checkbox"
                            checked={folderState.seasonYear}
                            disabled={pending}
                            onChange={(e) => updateModularFolder({ seasonYear: e.target.checked })}
                          />
                          Sezon yılı
                        </label>
                      )}
                      {countryCheckbox}
                      {!showSeasonStyle && countryCategoryInput}
                    </div>
                    {showSeasonStyle && (
                      <div className="folder-style-controls">
                        <div className="folder-style-select-label">
                          <span>Sezon stili</span>
                          <select
                            aria-label="Sezon klasörü stili"
                            value={folderState.seasonStyle}
                            disabled={pending}
                            onChange={(e) =>
                              updateModularFolder({ seasonStyle: e.target.value as SeasonFolderStyle })
                            }
                          >
                            {SEASON_STYLE_OPTIONS.map((style) => (
                              <option key={style} value={style}>
                                {seasonFolderExample(style, seasonPreviewTitle, previewSeason, previewSeasonYear)}
                              </option>
                            ))}
                          </select>
                        </div>
                        {countryCategoryInput}
                      </div>
                    )}
                  </div>
                )}
                {customDraft.kind === "Film" && countryCheckbox && (
                  <div className="folder-layer-card">
                    <div className="folder-layer-row">{countryCheckbox}{countryCategoryInput}</div>
                  </div>
                )}
                {(originalTitle || turkishTitle) && (
                  <div className="folder-layer-card production-title-style-card">
                    <div className="folder-style-controls production-title-style-controls">
                      <div className="folder-style-select-label">
                        <span>Yapım adı</span>
                        <select aria-label="Yapım adı biçimi" value={productionTitleStyle}
                          disabled={pending} onChange={(e) => {
                            const nextStyle = e.target.value as ProductionTitleStyle;
                            const nextTitle = formatProductionTitle(matchedProductionTitle, originalTitle, nextStyle, turkishTitle);
                            const updated = { ...customDraft, titleStyle: nextStyle, titleOverride: nextTitle };
                            (onReorderOrToggleFields ?? onChangeDraft)(updated);
                          }}>
                          <option value="matched">Eşleşen ad</option>
                          {originalTitle && <option value="original">Orijinal ad</option>}
                          {originalTitle && <option value="matched-dash-original">Eşleşen ad - Orijinal ad</option>}
                          {originalTitle && <option value="matched-paren-original">Eşleşen ad (Orijinal ad)</option>}
                          {originalTitle && <option value="original-dash-matched">Orijinal ad - Eşleşen ad</option>}
                          {originalTitle && <option value="original-paren-matched">Orijinal ad (Eşleşen ad)</option>}
                          {turkishTitle && <option value="turkish">Türkçe ad</option>}
                          {turkishTitle && originalTitle && <option value="turkish-dash-original">Türkçe ad - Orijinal ad</option>}
                          {turkishTitle && originalTitle && <option value="turkish-paren-original">Türkçe ad (Orijinal ad)</option>}
                          {turkishTitle && !originalTitle && <option value="turkish-dash-matched">Türkçe ad - Eşleşen ad</option>}
                          {turkishTitle && !originalTitle && <option value="turkish-paren-matched">Türkçe ad (Eşleşen ad)</option>}
                        </select>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              <label className="folder-custom-toggle">
                <input
                  type="checkbox"
                  checked={folderState.isCustom}
                  disabled={pending}
                  onChange={(e) => updateModularFolder({ isCustom: e.target.checked })}
                />
                Özel şablon kullan
              </label>

              {folderState.isCustom && (
                <div className="folder-custom-box">
                  <div className="wire-two-col folder-custom-grid">
                    <label>Ana klasör şablonu
                      <input
                        value={customDraft.rootTemplate ?? ""}
                        placeholder="{title} ({series_years})"
                        disabled={pending}
                        onFocus={() => setActiveTemplateField("root")}
                        onChange={(e) => onChangeDraft({ ...customDraft, rootTemplate: e.target.value })}
                        onBlur={() => onReorderOrToggleFields(customDraft)}
                      />
                    </label>
                    {customDraft.kind !== "Film" && (
                      <label>Sezon klasörü şablonu
                        <input
                          value={customDraft.seasonTemplate ?? ""}
                          placeholder="{title} {season} ({season_years})"
                          disabled={pending}
                          onFocus={() => setActiveTemplateField("season")}
                          onChange={(e) => onChangeDraft({ ...customDraft, seasonTemplate: e.target.value })}
                          onBlur={() => onReorderOrToggleFields(customDraft)}
                        />
                      </label>
                    )}
                  </div>
                  <div className="folder-token-chips" aria-label="Şablon etiketleri">
                    {CUSTOM_TEMPLATE_TOKENS
                      .filter((t) => customDraft.kind !== "Film" || !t.seriesOnly)
                      .map((t) => (
                        <button
                          key={t.token}
                          type="button"
                          className="folder-token-chip"
                          disabled={pending}
                          title={`${t.token} ekle`}
                          onClick={() => insertTemplateToken(t.token)}
                        >
                          + {t.label}
                        </button>
                      ))}
                  </div>
                </div>
              )}
            </div>

            {(folderState.isCustom || folderState.rootEnabled || folderState.seasonEnabled || Boolean(countryFoldersEnabled && countryCategory)) && (() => {
              const fullFolderPreview = `${countryFoldersEnabled && countryCategory ? `📁 ${countryCategory} › ` : ""}${buildFolderPreview(customDraft, seasonPreviewTitle, previewSeason, previewSeasonYear)}`;
              return (
                <div className="archive-folder-preview" aria-label="Canlı klasör önizlemesi" title={fullFolderPreview}>
                  <span className="archive-folder-preview-text">{fullFolderPreview}</span>
                </div>
              );
            })()}
            {(onAutoFillYears || folderState.isCustom || (folderState.rootEnabled && folderState.rootYear) || (folderState.seasonEnabled && folderState.seasonYear)) && (
              <>
                {onAutoFillYears && (
                  <div className="year-lookup-row">
                    {onChangeImdbId ? (
                      <>
                        <span className="imdb-brand-badge" title="IMDb ID" aria-hidden="true">IMDb</span>
                        <div className="year-imdb-field">
                          <input
                            className="year-imdb-input"
                            type="text"
                            aria-label="IMDb ID (isteğe bağlı)"
                            title="IMDb ID girip Enter ile arayın veya boş bırakıp büyüteçle yenileyin"
                            placeholder="IMDb ID (örn. tt2531336)"
                            value={imdbIdInput}
                            disabled={pending || !canAutoFillYears}
                            onChange={(e) => onChangeImdbId(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
                              e.preventDefault();
                              e.stopPropagation();
                              if (!e.repeat) onAutoFillYears();
                            }}
                          />
                          <button
                            type="button"
                            aria-label={imdbIdInput.trim() ? "IMDb ID ile ara" : "Yapım Bilgisi Bul"}
                            title={imdbIdInput.trim() ? "IMDb ID ile ara (Enter)" : "Yapım bilgisini ara veya yenile"}
                            disabled={pending || !canAutoFillYears}
                            onClick={onAutoFillYears}
                          >
                            <Search size={13} aria-hidden="true" />
                          </button>
                        </div>
                      </>
                    ) : (
                      <button
                        type="button"
                        className="year-lookup-btn"
                        title="Yapım yılını, posterini, açıklamasını ve ülkesini getir"
                        disabled={pending || !canAutoFillYears}
                        onClick={onAutoFillYears}
                      >
                        <Search size={13} aria-hidden="true" /> Yapım Bilgisi Bul
                      </button>
                    )}
                  </div>
                )}
                {matchedShow && (
                  <MatchedShowCard
                    key={`${matchedShow.posterUrl ?? matchedShow.title}:${matchedShow.page?.site ?? ""}:${matchedShow.page?.id ?? ""}`}
                    show={matchedShow}
                    poster={matchedShow.posterUrl ? posterCache[matchedShow.posterUrl] : undefined}
                  />
                )}
                {yearCandidates.length > 0 && onSelectYearCandidate && !(reviewOpen && inlineCandidatesOpen) && (
                  <div
                    className="year-candidates-box"
                    role="region"
                    aria-label="Yapım adayları"
                    onMouseLeave={() => setHoveredCandidate(null)}
                  >
                    <span className="year-candidates-title">Aynı adda birden fazla yapım bulundu — seçin:</span>
                    <ul className="year-candidates-list">
                      {yearCandidates.map((c) => (
                        <li key={`${c.source}-${c.id}`}>
                          <button
                            type="button"
                            disabled={pending}
                            onMouseEnter={(e) => handleHoverCandidate(c, e.currentTarget)}
                            onFocus={(e) => handleHoverCandidate(c, e.currentTarget)}
                            onBlur={() => setHoveredCandidate(null)}
                            onClick={() => {
                              setHoveredCandidate(null);
                              onSelectYearCandidate(c);
                            }}
                          >
                            <strong>{c.title}</strong> ({c.year || "?"}{c.detail ? ` · ${c.detail}` : ""})
                          </button>
                        </li>
                      ))}
                    </ul>
                    {hoveredCandidate && (
                      <div
                        className="year-candidate-poster-popover"
                        style={{ top: hoveredCandidate.top, left: hoveredCandidate.left }}
                        role="tooltip"
                      >
                        {(() => {
                          const url = hoveredCandidate.candidate.posterUrl;
                          const state = url ? posterCache[url] : "none";
                          if (state && state !== "loading" && state !== "none") {
                            return (
                              <img
                                className="year-candidate-poster-img"
                                src={state}
                                alt={`${hoveredCandidate.candidate.title} posteri`}
                              />
                            );
                          }
                          return (
                            <div className="year-candidate-poster-placeholder">
                              {state === "loading" ? "Poster yükleniyor…" : "Poster bulunamadı"}
                            </div>
                          );
                        })()}
                        <div className="year-candidate-poster-meta">
                          <strong>{hoveredCandidate.candidate.title}</strong>
                          <span>
                            {hoveredCandidate.candidate.year || "?"}
                            {hoveredCandidate.candidate.detail ? ` · ${hoveredCandidate.candidate.detail}` : ""}
                          </span>
                        </div>
                      </div>
                    )}
                  </div>
                )}
                <div className="wire-two-col archive-year-grid">
                  {([
                    ["seriesFirstYear", customDraft.kind === "Film" ? "Yapım yılı" : "Başlangıç yılı", customDraft.includeSeriesFolder !== false],
                    ["seriesLastYear", "Bitiş yılı", customDraft.kind !== "Film" && customDraft.includeSeriesFolder !== false],
                    ["seasonFirstYear", "Sezon başlangıç yılı", customDraft.kind !== "Film" && customDraft.folder !== "Mini dizi / tek sezon / belgesel" && customDraft.includeSeasonFolder !== false],
                    ["seasonLastYear", "Sezon bitiş yılı", customDraft.kind !== "Film" && customDraft.folder !== "Mini dizi / tek sezon / belgesel" && customDraft.includeSeasonFolder !== false],
                  ] as const).filter(([, , enabled]) => enabled).map(([field, label]) => (
                    <label key={field}>{label}
                      <input value={customDraft[field] ?? ""} inputMode={field === "seriesLastYear" ? "text" : "numeric"} maxLength={4} disabled={pending}
                        title={field === "seriesLastYear" ? "Bitiş yılı (örn. 2024 veya devam ediyorsa –)" : undefined}
                        onChange={(event) => {
                          const raw = event.target.value.trim();
                          const cleaned = field === "seriesLastYear" && (raw === "-" || raw === "–" || raw === "—")
                            ? "–"
                            : raw.replace(/\D/g, "");
                          const next: CustomNamingProfile = {
                            ...customDraft,
                            [field]: cleaned,
                            ...(field === "seasonFirstYear" || field === "seasonLastYear" ? { seasonYearMap: undefined } : {}),
                          };
                          if (cleaned.length === 0 || cleaned.length === 4 || cleaned === "–") {
                            onReorderOrToggleFields(next);
                          } else {
                            onChangeDraft(next);
                          }
                        }} />
                    </label>
                  ))}
                </div>
              </>
            )}
            </div>
            <div hidden={sidebarTab !== "fields"} className="sidebar-tab-panel">
              <div className="wire-two-col">
                <label>
                  <span>Bileşen ayırıcı</span>
                  <select aria-label="Ayırıcı" title="Dosya adı bileşenlerinin ayırıcısı" value={customDraft.separator} disabled={pending}
                    onChange={(e) => onReorderOrToggleFields({ ...customDraft, separator: e.target.value as CustomNamingProfile["separator"] })}>
                    <option value=".">Nokta (.)</option>
                    <option value=" - ">Tire ve boşluk ( - )</option>
                    <option value=" ">Boşluk</option>
                    <option value="_">Alt çizgi (_)</option>
                    <option value="-">Tire (-)</option>
                    <option value="∕">Yan çizgi (∕)</option>
                    <option value="∖">Ters yan çizgi (∖)</option>
                  </select>
                </label>
                <label>
                  <span>Yayıncı ayırıcı</span>
                  <select aria-label="Yayıncı öncesi ayırıcı" title="Yayıncı adından önce gelen ayırıcı" value={customDraft.groupSeparator ?? "-"} disabled={pending}
                    onChange={(e) => onReorderOrToggleFields({ ...customDraft, groupSeparator: e.target.value as CustomNamingProfile["groupSeparator"] })}>
                    <option value="-">Tire (-)</option>
                    <option value=".">Nokta (.)</option>
                    <option value="Bileşen ayırıcısı">Bileşen ayırıcısı</option>
                  </select>
                </label>
              </div>
            {(() => {
              const active = customDraft.fields?.length
                ? customDraft.fields
                : (customDraft.kind === "Film" ? DEFAULT_MOVIE_FIELDS : DEFAULT_SERIES_FIELDS);
              const ordered = [
                ...active,
                ...NAMING_FIELDS.map((f) => f.id).filter((id) => !active.includes(id)),
              ];
              const moveField = (id: string, delta: -1 | 1) => {
                const idx = active.indexOf(id);
                const nextIdx = idx + delta;
                if (idx < 0 || nextIdx < 0 || nextIdx >= active.length) return;
                const next = [...active];
                [next[idx], next[nextIdx]] = [next[nextIdx], next[idx]];
                onReorderOrToggleFields({ ...customDraft, fields: next });
              };
              const toggleField = (id: string, enabled: boolean) => {
                const next = enabled ? [...active, id] : active.filter((item) => item !== id);
                if (next.length === 0) return;
                onReorderOrToggleFields({ ...customDraft, fields: next });
              };
              return (
                <div className="wire-field-block">
                  <ul className="naming-field-list" aria-label="Dosya adı bileşenleri">
                    {ordered.map((id) => {
                      const meta = NAMING_FIELDS.find((f) => f.id === id);
                      const enabled = active.includes(id);
                      const pos = active.indexOf(id);
                      const manualVal = customDraft.fallbackFields?.[id] ?? "";
                      const isMissing = enabled && missingFields.includes(id) && !manualVal.trim();
                      const supportsManual = isMissing || manualVal.trim().length > 0;
                      const example = meta?.example ?? "";
                      return (
                        <li key={id} className={isMissing ? "naming-field-row is-missing" : "naming-field-row"}>
                          <label className="naming-field-label">
                            <input type="checkbox" checked={enabled} disabled={pending}
                              onChange={(e) => toggleField(id, e.target.checked)} />
                            <span>{enabled ? `${pos + 1}. ` : ""}{meta?.label ?? id}</span>
                            {isMissing && <span className="naming-missing-badge">Eksik</span>}
                          </label>
                          {enabled && supportsManual && example ? (
                            id === "source" ? (
                              <span className="naming-source-combo">
                                <select
                                  className="naming-field-manual-select"
                                  aria-label="Kaynak türü seç"
                                  value={(KNOWN_SOURCE_TYPES as readonly string[]).includes(manualVal) ? manualVal : ""}
                                  disabled={pending}
                                  onChange={(e) => {
                                    if (!e.target.value) return;
                                    onReorderOrToggleFields({
                                      ...customDraft,
                                      fallbackFields: {
                                        ...(customDraft.fallbackFields ?? {}),
                                        source: e.target.value,
                                      },
                                    });
                                  }}
                                >
                                  <option value="">Kaynak seç…</option>
                                  {KNOWN_SOURCE_TYPES.map((src) => (
                                    <option key={src} value={src}>{src}</option>
                                  ))}
                                </select>
                                <input
                                  className="naming-field-manual"
                                  aria-label={`${meta?.label ?? id} elle değer`}
                                  placeholder="veya yaz"
                                  value={manualVal}
                                  disabled={pending}
                                  onChange={(e) =>
                                    onChangeDraft({
                                      ...customDraft,
                                      fallbackFields: {
                                        ...(customDraft.fallbackFields ?? {}),
                                        [id]: e.target.value,
                                      },
                                    })
                                  }
                                  onBlur={() => onReorderOrToggleFields(customDraft)}
                                />
                              </span>
                            ) : (
                              <input
                                className="naming-field-manual"
                                aria-label={`${meta?.label ?? id} elle değer`}
                                placeholder={example}
                                value={manualVal}
                                disabled={pending}
                                onChange={(e) =>
                                  onChangeDraft({
                                    ...customDraft,
                                    fallbackFields: {
                                      ...(customDraft.fallbackFields ?? {}),
                                      [id]: e.target.value,
                                    },
                                  })
                                }
                                onBlur={() => onReorderOrToggleFields(customDraft)}
                              />
                            )
                          ) : (
                            example && <span className="naming-field-example">{example}</span>
                          )}
                          {enabled && (
                            <span className="wire-order-btns">
                              <button type="button" disabled={pending || pos <= 0}
                                aria-label={`Yukarı taşı: ${meta?.label ?? id}`}
                                onClick={() => moveField(id, -1)}>↑</button>
                              <button type="button" disabled={pending || pos >= active.length - 1}
                                aria-label={`Aşağı taşı: ${meta?.label ?? id}`}
                                onClick={() => moveField(id, 1)}>↓</button>
                            </span>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                  {active.includes("year") && (
                    <label className="year-paren-option">
                      <input type="checkbox" checked={customDraft.yearParentheses} disabled={pending}
                        onChange={(e) => onReorderOrToggleFields({ ...customDraft, yearParentheses: e.target.checked })} />
                      {" "}Dosya adında yılı parantez içinde yaz (örn. (2024))
                    </label>
                  )}
                </div>
              );
            })()}
            </div>
          </div>
        </aside>
      )}
    </div>
  );
}
