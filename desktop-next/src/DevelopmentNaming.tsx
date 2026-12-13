import { FeedbackNotice, type FeedbackTone } from "./FeedbackNotice";
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  Check,
  CheckSquare,
  ChevronDown,
  ChevronRight,
  FilePlus2,
  Film,
  FolderInput,
  FolderOpen,
  FolderTree,
  History,
  ListVideo,
  Pencil,
  RotateCcw,
  Search,
  Settings2,
  Sparkles,
  Subtitles,
  Tag,
  Trash2,
} from "lucide-react";
import {
  applyDevelopmentBatch, applyDevelopmentRename, applyDevelopmentTransfer,
  prepareDevelopmentBatch, prepareDevelopmentRename, prepareDevelopmentTransfer, previewDevelopmentName,
  prepareSelectedRename, prepareSelectedBatch, prepareSelectedFolder, prepareSelectedTransfer, prepareDroppedRename,
  replanNamingProfile, reviseNamingTargetsBatch, loadNamingPresets, saveNamingPresets, openNamingResultFolder,
  listDevelopmentRenameHistory, resumeDevelopmentTransfer, undoDevelopmentRename, undoDevelopmentTransfer,
  addNamingSidecars, inspectNamingPlan, lookupArchiveSeriesYears, searchSeriesPoster, lookupNamingEpisode, reviseNamingTarget, retainNamingPlanSources, searchNamingTmdb, type ArchiveSeriesYearsDto, type NamingMediaInfo, type NamingOnlineInfo, type TmdbNamingMatch, type YearLookupCandidateDto,
  type CustomNamingProfile, type DevelopmentNamingProfile, type DevelopmentRenameHistoryEntry, type StoredNamingPreset,
} from "./services/native";
import NativeDrop from "./NativeDrop";
import { readCountryFoldersEnabled, saveCountryFoldersEnabled,
  suggestedCountryCategory, type ArchiveCountryCategory } from "./archiveCountryFolders";
import { choiceForDecision, manualProduction, productionChoices, productionEvidence, readRememberedProduction, rememberProduction, resolveProduction, type ProductionChoice, type ProductionDecision } from "./productionDetection";
import NamingLookupCards from "./NamingLookupCards";
import NamingProfileSidebar, { DEFAULT_SERIES_FIELDS } from "./NamingProfileSidebar";

const defaultCustomProfile: CustomNamingProfile = {
  kind: "Dizi",
  separator: ".",
  groupSeparator: "-",
  fields: DEFAULT_SERIES_FIELDS,
  folder: "Kompakt Düzen",
  yearParentheses: false,
};

function extractArchiveSeason(text: string) {
  const match = text.match(/(?:^|[^\p{L}\d])(?:S(\d{1,2})E\d{1,3}|(\d{1,2})x\d{1,3}|(?:S|Sezon[ ._-]+|Season[ ._-]+)(\d{1,2})(?![\p{L}\d])|(\d{1,2})\.\s+Sezon\b)/iu);
  const value = match?.[1] ?? match?.[2] ?? match?.[3] ?? match?.[4];
  return value === undefined ? undefined : Number(value);
}

function archiveTitleFromSource(source: string) {
  const basename = source.split(/[\\/]/).pop()?.replace(/\.[^.]+$/, "") ?? "";
  const episode = /(?:^|[^\p{L}\d])(?:(?:S\d{1,2}[ ._-]*)?E\d{1,3}|\d{1,2}x\d{1,3})(?!\d)/iu.exec(basename);
  if (!episode) return;
  const prefix = basename.slice(0, episode.index);
  const year = /\b(?:19|20)\d{2}\b/.exec(prefix);
  return prefix.slice(0, year?.index ?? prefix.length).replace(/[._]+/g, " ").replace(/^[ ()-]+|[ ()-]+$/g, "");
}

function plannedProduction(source: string) {
  const filename = source.split(/[\\/]/).pop() ?? "";
  if (!/\.(mkv|mp4|avi|mov|m4v|wmv|ts|webm|flv|mpg|mpeg)$/i.test(filename)) return undefined;
  const stem = filename.replace(/\.[^.]+$/, "");
  return /(?:^|[^a-z0-9])(?:(?:s\d{1,2})?e\d{1,3}|\d{1,2}x\d{1,3})(?!\d)/i.test(stem) ? "Dizi" : "Film";
}

function asProduction(draft: CustomNamingProfile, kind: CustomNamingProfile["kind"]): CustomNamingProfile {
  if (draft.kind === kind) return draft;
  const flat = draft.folder === "Klasörleme yok";
  return {
    ...draft,
    kind,
    folder: flat ? "Klasörleme yok" : kind === "Film" ? "Film Klasörü" : "Kompakt Düzen",
    fields: undefined,
    yearParentheses: kind === "Film",
    includeSeriesFolder: !flat,
    includeSeasonFolder: !flat && kind !== "Film",
    rootTemplate: undefined,
    seasonTemplate: undefined,
    seriesFirstYear: "",
    seriesLastYear: "",
    seasonFirstYear: "",
    seasonLastYear: "",
    seasonYearMap: undefined,
  };
}

function withoutProductionYears(profile: CustomNamingProfile): CustomNamingProfile {
  return {
    ...profile,
    seriesFirstYear: "",
    seriesLastYear: "",
    seasonFirstYear: "",
    seasonLastYear: "",
    seasonYearMap: undefined,
  };
}

function readStoredNamingProfile(key: string, archive: boolean): CustomNamingProfile | undefined {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return;
    const value: CustomNamingProfile = JSON.parse(raw);
    if (value && (["Dizi", "Mini Dizi", "Belgesel", "Film"].includes(value.kind))
      && [".", " ", "_", "-", " - "].includes(value.separator)
      && ["Kompakt Düzen", "Sezon Klasörü", "Klasörleme yok", "Film Klasörü",
        "Türkçe Klasörleme", "Standart Sezon Düzeni", "Türkçe Sıralı", "Dizi Adı S01", "S01 - Yapım Adı",
        "Yapım Adı - 1. Sezon", "Mini dizi / tek sezon / belgesel", "Özel Arşiv Formatım"].includes(value.folder)
      && [value.includeSeriesFolder, value.includeSeasonFolder].every((flag) => flag === undefined || typeof flag === "boolean")
      && [value.seriesFirstYear, value.seriesLastYear, value.seasonFirstYear, value.seasonLastYear]
        .every((year) => year === undefined || typeof year === "string")
      && typeof value.yearParentheses === "boolean") return archive ? withoutProductionYears(value) : value;
  } catch {
    return undefined;
  }
}

function hasReleaseGroup(path: string): boolean {
  const name = path.split(/[\\/]/).pop() ?? "";
  const extension = name.lastIndexOf(".");
  const stem = extension > 0 && extension < name.length - 1 ? name.slice(0, extension) : name;
  if (/(?:-|[. _])\[[A-Za-z0-9][A-Za-z0-9_-]*\]$/.test(stem)) return true;
  if (/-[A-Za-z0-9][A-Za-z0-9_]*$/.test(stem)) return true;
  const group = /(?:x26[45]|HEVC|AVC|AV1|H\.?26[45]|\d{1,2}CH)(?:[. _]+| - )([A-Za-z\u0130\u0131\u017f\u212a][A-Za-z0-9\u0130\u0131\u017f\u212a]*)$/i.exec(stem)?.[1];
  return Boolean(group && !/^(?:HEVC|AVC|AV1|HDR|HDR10|DV|DoV[i\u0130\u0131]|AAC|AC3|DTS|x26[45]|H26[45])$/i.test(group));
}

function installmentTitle(raw: string): { base: string; season: number } {
  const title = raw.replace(/[._]+/g, " ").replace(/\s+/g, " ").trim();
  const suffix = title.match(/^(.+?)[\s-]+(I{1,3}|IV|V|VI{1,3}|IX|X|[1-9]|1[0-9]|20)$/i);
  if (!suffix || !suffix[1].trim()) return { base: title, season: 1 };
  const number = suffix[2].toUpperCase();
  const roman = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];
  return { base: suffix[1].trim(), season: Number(number) || roman.indexOf(number) + 1 };
}

function installmentKey(title: string) {
  return title.normalize("NFKC").toLowerCase().replace(/^the\s+/, "").replace(/[^\p{L}\p{N}]+/gu, "");
}

function fileInstallment(source: string) {
  const name = source.split(/[\\/]/).pop() ?? "";
  const episode = name.match(/(?:^|[.\s_-])(?:s0?1[.\s_-]*e\d{1,3}|0?1x\d{1,3})/i);
  if (episode?.index === undefined) return undefined;
  const title = name.slice(0, episode.index).replace(/[.\s_-]+(?:19|20)\d{2}$/, "");
  return installmentTitle(title);
}

interface NamedPreset {
  name: string;
  profile: CustomNamingProfile;
}

const PRESETS_KEY = "mediasist.naming.presets.v1";

function readStoredPresets(): NamedPreset[] {
  try {
    const raw = localStorage.getItem(PRESETS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed)
      ? parsed.filter((p): p is NamedPreset =>
          p && typeof p.name === "string" && p.name.trim().length > 0 && typeof p.profile === "object")
      : [];
  } catch {
    return [];
  }
}

export default function DevelopmentNaming({ filePicker = false, archive = false, unified = false, active = true, onOpenInMkv }: {
  filePicker?: boolean;
  archive?: boolean;
  unified?: boolean;
  active?: boolean;
  onOpenInMkv?: (source: string) => void;
}) {
  const [filename, setFilename] = useState("");
  const [profile, setProfile] = useState<"seriesCompact" | "movie">("seriesCompact");
  const profileKey = archive ? "mediasist.archive.profile.v1" : "mediasist.naming.profile.v1";
  function storeProfile(profile: CustomNamingProfile) {
    localStorage.setItem(profileKey, JSON.stringify(archive ? withoutProductionYears(profile) : profile));
  }
  const [customProfile, setCustomProfile] = useState<CustomNamingProfile | undefined>(
    () => filePicker ? readStoredNamingProfile(profileKey, archive) : undefined,
  );
  const [presets, setPresets] = useState<StoredNamingPreset[]>(() => filePicker ? readStoredPresets() : []);

  useEffect(() => {
    if (!filePicker) return;
    let mounted = true;
    loadNamingPresets().then((diskPresets) => {
      if (!mounted) return;
      if (diskPresets.length > 0) {
        setPresets(diskPresets);
        try { localStorage.setItem(PRESETS_KEY, JSON.stringify(diskPresets)); } catch { /* ignore */ }
      }
    }).catch(() => { /* fallback to localStorage in tests/dev */ });
    return () => { mounted = false; };
  }, [filePicker]);
  const [presetNameInput, setPresetNameInput] = useState("");
  const [selectedPresetName, setSelectedPresetName] = useState<string | undefined>(undefined);
  const [imdbIdInput, setImdbIdInput] = useState("");
  const [yearCandidates, setYearCandidates] = useState<YearLookupCandidateDto[]>([]);
  const [matchedShow, setMatchedShow] = useState<{
    title: string;
    years: string;
    countries?: string[];
    posterUrl?: string;
    detail: string;
    overview: string;
    episodeMatch?: { provider: string; id: number; source: string };
  }>();
  const [optionsOpen, setOptionsOpen] = useState(filePicker);
  const [archiveView, setArchiveView] = useState<"files" | "tree">("files");
  const [customDraft, setCustomDraft] = useState<CustomNamingProfile>(() =>
    customProfile ?? { ...defaultCustomProfile, folder: archive ? "Kompakt Düzen" : "Klasörleme yok" },
  );
  const [autoProduction, setAutoProduction] = useState(archive);
  const [productionDecisions, setProductionDecisions] = useState<Record<string, ProductionDecision>>({});
  const [confirmedDrafts, setConfirmedDrafts] = useState(false);
  const [syncInternalTitle, setSyncInternalTitle] = useState(false);
  const [transferUsed, setTransferUsed] = useState(false);
  const [preview, setPreviewText] = useState("");
  const [previewTone, setPreviewTone] = useState<FeedbackTone>();
  function setPreview(message: string, tone?: FeedbackTone) {
    setPreviewText(message);
    setPreviewTone(tone);
  }
  const [action, setAction] = useState<"preview" | "prepare" | "apply" | "undo" | "history" | "batchPrepare" | "batchApply" | "inspect" | "revise" | "lookup">();
  const [batchInput, setBatchInput] = useState("");
  const [batchPlan, setBatchPlan] = useState<Awaited<ReturnType<typeof prepareDevelopmentBatch>>>();
  const [plan, setPlan] = useState<Awaited<ReturnType<typeof prepareDevelopmentRename>> & { transfer: boolean }>();
  const [lastMove, setLastMove] = useState<Awaited<ReturnType<typeof applyDevelopmentRename>> & { transfer: boolean }>();
  const [hasOutputFolder, setHasOutputFolder] = useState(false);
  const [history, setHistory] = useState<(DevelopmentRenameHistoryEntry & { transfer: boolean })[]>();
  const [historyError, setHistoryError] = useState("");
  const pending = action !== undefined;
  const effectiveProfile: DevelopmentNamingProfile = customProfile ?? profile;

  const namingPlanId = batchPlan?.id ?? (plan?.transfer ? undefined : plan?.id);
  useEffect(() => { setConfirmedDrafts(false); }, [namingPlanId]);
  useEffect(() => {
    if (!namingPlanId) setMatchedShow(undefined);
  }, [namingPlanId]);
  const [countryFoldersEnabled, setCountryFoldersEnabled] = useState(readCountryFoldersEnabled);
  const [countryCategory, setCountryCategory] = useState<ArchiveCountryCategory>();
  const [countryRoutes, setCountryRoutes] = useState<Record<string, ArchiveCountryCategory>>({});
  const [countryMatchSources, setCountryMatchSources] = useState<string[]>([]);

  const [analysis, setAnalysis] = useState<{ id: string; series?: NamingMediaInfo[]; film?: NamingMediaInfo[] }>();

  const [edit, setEdit] = useState<{ id: string; source: string; target: string }>();
  const activeEdit = edit?.id === namingPlanId ? edit : undefined;

  const [online, setOnline] = useState<{ id: string; source: string; result: NamingOnlineInfo }>();
  const visibleOnline = online?.id === namingPlanId ? online : undefined;
  const series = typeof effectiveProfile === "string"
    ? effectiveProfile === "seriesCompact" : effectiveProfile.kind !== "Film";
  const analysisMode = series ? "series" : "film";
  const visibleAnalysis = analysis?.id === namingPlanId ? analysis?.[analysisMode] : undefined;

  const [tmdb, setTmdb] = useState<{ id: string; source: string; rows: TmdbNamingMatch[] }>();
  const visibleTmdb = tmdb?.id === namingPlanId ? tmdb : undefined;

  async function lookupTmdb(source: string) {
    if (!namingPlanId || pending) return;
    setAction("lookup");
    setTmdb(undefined);
    setPreview("");
    try {
      const rows = await searchNamingTmdb(namingPlanId, source, series);
      setTmdb({ id: namingPlanId, source, rows });
    } catch (error) {
      setPreview(errorMessage(error, "TMDB sorgusu tamamlanamadı."), "error");
    } finally {
      setAction(undefined);
    }
  }

  async function lookupOnline(source: string, showId?: number) {
    if (!namingPlanId || pending) return;
    setAction("lookup");
    setPreview("");
    if (showId === undefined) setOnline(undefined);
    try {
      const result = await lookupNamingEpisode(namingPlanId, source, series, showId);
      setOnline({ id: namingPlanId, source, result });
    } catch (error) {
      setPreview(errorMessage(error, "Çevrimiçi bilgi alınamadı."), "error");
    } finally {
      setAction(undefined);
    }
  }

  async function saveTarget(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!activeEdit || pending) return;
    setAction("revise");
    setPreview("");
    try {
      const revised = await reviseNamingTarget(activeEdit.id, activeEdit.source, activeEdit.target);
      if (batchPlan) {
        setBatchPlan(revised);
      } else if (plan && revised.moves[0]) {
        setPlan({ ...plan, ...revised.moves[0], id: revised.id });
      }
      setAnalysis((current) => current?.id === activeEdit.id ? { ...current, id: revised.id } : current);
      setEdit(undefined);
      setPreview("Hedef adı güncellendi. Plan onay bekliyor.");
    } catch (error) {
      setPreview(errorMessage(error, "Hedef adı güncellenemedi."), "error");
    } finally {
      setAction(undefined);
    }
  }

  async function inspectPlan() {
    if (!namingPlanId || pending) return;
    setAction("inspect");
    setPreview("");
    try {
      const batch = { id: namingPlanId, moves: plannedMoves };
      const collection = series && mayBeCollection(batch);
      const rows = await inspectNamingPlan(namingPlanId, series, collection ? undefined : matchedShow?.episodeMatch);
      const revised = collection ? await planCollection(batch, rows) : undefined;
      if (revised) {
        if (revised.moves.length === 1) {
          setBatchPlan(undefined);
          setPlan({ ...revised.moves[0], id: revised.id, transfer: false });
        } else {
          setPlan(undefined);
          setBatchPlan(revised);
        }
      }
      setAnalysis((current) => ({
        ...(current?.id === namingPlanId ? current : { id: namingPlanId }),
        id: revised?.id ?? namingPlanId,
        [analysisMode]: rows,
      }));
      if (!revised) setPreview("Dosya bilgileri hazır.");
    } catch (error) {
      setPreview(errorMessage(error, "Dosya bilgileri okunamadı."), "error");
    } finally {
      setAction(undefined);
    }
  }

  const plannedMoves = batchPlan?.moves ?? (plan ? [plan] : []);
  const unresolvedProduction = archive && autoProduction ? plannedMoves.filter(({ source }) => {
    if (!productionEvidence(source)) return false;
    const status = productionDecisions[source]?.status;
    return status !== "matched" && status !== "manual";
  }).length : 0;
  const productionApprovalRequired = unresolvedProduction > 0 && !confirmedDrafts;

  const [appliedEpisodeTitles, setAppliedEpisodeTitles] = useState<Record<string, string>>({});
  const [collapsedSeasons, setCollapsedSeasons] = useState<string[]>([]);
  const fileListRef = useRef<HTMLDivElement>(null);
  const hasPlannedFiles = plannedMoves.length > 0;
  useLayoutEffect(() => {
    if (!active || !archive || !hasPlannedFiles || archiveView !== "files") return;
    const list = fileListRef.current;
    const panel = list?.closest<HTMLElement>(".naming-file-panel");
    const page = list?.closest<HTMLElement>(".page-content");
    if (!list || !panel || !page) return;

    const fitList = () => {
      if (window.matchMedia?.("(min-width: 1151px) and (min-height: 730px)").matches) {
        list.style.removeProperty("max-height");
        return;
      }
      if (!page.clientHeight) return;
      const pageBounds = page.getBoundingClientRect();
      const listBounds = list.getBoundingClientRect();
      const panelBounds = panel.getBoundingClientRect();
      const top = listBounds.top - pageBounds.top + page.scrollTop;
      const below = panelBounds.bottom - listBounds.bottom;
      const padding = Number.parseFloat(getComputedStyle(page).paddingBottom) || 0;
      const height = Math.max(96, Math.floor(page.clientHeight - top - below - padding - 2));
      list.style.maxHeight = `${height}px`;
    };

    fitList();
    const observer = typeof ResizeObserver === "undefined" ? undefined : new ResizeObserver(fitList);
    observer?.observe(page);
    observer?.observe(panel);
    window.addEventListener("resize", fitList);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", fitList);
      list.style.removeProperty("max-height");
    };
  }, [active, archive, archiveView, hasPlannedFiles]);
  const [selectedSource, setSelectedSource] = useState<string>();
  const activeMove = plannedMoves.find((m) => m.source === selectedSource) ?? plannedMoves[0];
  const foundEpisodeName = activeMove
    ? (visibleOnline?.source === activeMove.source ? visibleOnline.result.episodeName : undefined)
      ?? visibleAnalysis?.find((row) => row.source === activeMove.source)?.filename.episode_title
    : undefined;
  const [checkedRows, setCheckedRows] = useState<{ id: string; sources: string[] }>();
  const archiveBatchId = batchPlan?.id;
  const checked = checkedRows && checkedRows.id === archiveBatchId ? checkedRows.sources : [];

  const [collectionMapped, setCollectionMapped] = useState<string[]>([]);

  function mayBeCollection(batch: NonNullable<typeof batchPlan>) {
    const videos = batch.moves.filter(({ source }) => !/\.srt$/i.test(source));
    const titles = videos.map(({ source }) => fileInstallment(source));
    const base = installmentKey(titles[0]?.base ?? "");
    return archive && Boolean(base) && titles.some((title) => (title?.season ?? 0) > 1)
      && titles.every((title) => title && installmentKey(title.base) === base);
  }

  async function planCollection(batch: NonNullable<typeof batchPlan>, rows: NamingMediaInfo[]) {
    if (!mayBeCollection(batch)) return undefined;
    const videos = batch.moves.filter(({ source }) => !/\.srt$/i.test(source));
    const matches = videos.map(({ source }) => {
      const title = fileInstallment(source);
      const info = rows.find((row) => row.source === source);
      const show = info?.providerShow;
      if (!title || !info?.episodeFromProvider || !show || Number(info.filename.season) !== 1
        || !/^\d{1,3}$/.test(info.filename.number) || !info.filename.episode_title) return undefined;
      const canonical = installmentTitle(show.title);
      if (canonical.season !== title.season || installmentKey(canonical.base) !== installmentKey(title.base)
        || !/^\d{4}-\d{2}-\d{2}$/.test(show.premiered)) return undefined;
      return { source, canonical, show, filename: info.filename };
    });
    if (matches.some((match) => !match)) return undefined;
    const confirmed = matches.filter((match) => match !== undefined);
    const groups = new Map<number, { id: number; premiered: string }>();
    for (const { canonical, show } of confirmed) {
      const prior = groups.get(canonical.season);
      if (prior && prior.id !== show.id) return undefined;
      groups.set(canonical.season, show);
    }
    const verifiedBase = confirmed.find(({ canonical }) => canonical.season === 1);
    const name = fileInstallment((verifiedBase ?? confirmed[0]).source)!.base;
    if (!verifiedBase) {
      let lookup = await searchSeriesPoster(name, "");
      const candidates = lookup.candidates?.filter((candidate) =>
        candidate.source === "tvmaze" && installmentKey(candidate.title) === installmentKey(name));
      if (!lookup.providerId && candidates?.length === 1) {
        lookup = await searchSeriesPoster(name, "", candidates[0]);
      }
      if (!lookup.providerId || lookup.provider !== "tvmaze"
        || installmentKey(lookup.matchedTitle) !== installmentKey(name)
        || !/^\d{4}$/.test(lookup.seriesFirstYear)) return undefined;
      groups.set(1, { id: lookup.providerId, premiered: `${lookup.seriesFirstYear}-01-01` });
    }
    const ordered = [...groups.entries()].sort(([a], [b]) => a - b);
    if (new Set(ordered.map(([, show]) => show.id)).size !== ordered.length
      || ordered.some(([, show], i) => i > 0 && show.premiered <= ordered[i - 1][1].premiered)) return undefined;
    const start = ordered[0][1].premiered.slice(0, 4);
    const end = ordered[ordered.length - 1][1].premiered.slice(0, 4);
    const clean = (value: string) => value.replace(/[<>:"/\\|?*\u0000-\u001f]/g, " ").replace(/\s+/g, " ").trim().replace(/[. ]+$/, "");
    const archiveName = clean(name);
    const root = `${archiveName} (${start === end ? start : `${start}–${end}`})`;
    const revisions = confirmed.flatMap(({ source, canonical, show, filename }) => {
      const extension = source.slice(source.lastIndexOf("."));
      const episode = `E${filename.number.padStart(2, "0")}${filename.number_last ? `E${filename.number_last.padStart(2, "0")}` : ""}`;
      const season = `S${String(canonical.season).padStart(2, "0")}`;
      const stem = `${clean(show.title)} - ${season}${episode} - ${clean(filename.episode_title)}`;
      const folder = `${root}/${archiveName} ${season}`;
      const originalStem = source.slice(0, source.lastIndexOf(".")).replace(/\\/g, "/").toLowerCase();
      const companions = batch.moves.filter(({ source: candidate }) => {
        const key = candidate.replace(/\\/g, "/").toLowerCase();
        return [".srt", ".tr.srt", ".tur.srt", ".en.srt", ".eng.srt"].some((suffix) => key === originalStem + suffix);
      }).map(({ source: subtitle }) => ({ source: subtitle, target: `${folder}/${stem}${subtitle.slice(originalStem.length)}` }));
      return [{ source, target: `${folder}/${stem}${extension}` }, ...companions];
    });
    const revised = await reviseNamingTargetsBatch(batch.id, revisions, true);
    setCollectionMapped(videos.map(({ source }) => source));
    setPreview(`${archiveName} · Arşiv sezonları otomatik hazırlandı. Hedefleri kontrol edip onaylayın.`);
    return revised;
  }

  function decisionProfile(base: CustomNamingProfile, decision: ProductionDecision): CustomNamingProfile {
    const kind = decision.format === "movie" ? "Film" : decision.kind ?? "Dizi";
    const result = decision.result;
    const next = asProduction(withoutProductionYears(base), kind);
    if (next.folder !== "Klasörleme yok" && decision.format === "series" && (kind === "Mini Dizi" || kind === "Belgesel")) {
      next.folder = "Mini dizi / tek sezon / belgesel";
      next.includeSeriesFolder = true;
      next.includeSeasonFolder = Object.keys(result?.seasonYears ?? {}).length > 1;
    }
    return { ...next, seriesFirstYear: result?.seriesFirstYear ?? "", seriesLastYear: result?.seriesLastYear ?? "",
      seasonYearMap: decision.format === "series" ? result?.seasonYears : undefined };
  }

  function profilesForMoves(moves: { source: string }[], decisions: Record<string, ProductionDecision>, base: CustomNamingProfile) {
    const profiles: Record<string, CustomNamingProfile> = {};
    for (const { source } of moves) {
      let decision = decisions[source];
      if (!decision && /\.(srt|ass|ssa|sub|vtt)$/i.test(source)) {
        const stem = source.replace(/\.[^.]+$/, "").toLowerCase();
        const matches = moves.filter(move => productionEvidence(move.source)).filter(move => {
          const video = move.source.replace(/\.[^.]+$/, "").toLowerCase();
          return stem === video || [".tr", ".tur", ".en", ".eng"].some(suffix => stem === video + suffix);
        });
        if (matches.length === 1) decision = decisions[matches[0].source];
      }
      if (decision?.kind && decision.format && (decision.status === "matched" || decision.status === "manual" || decision.status === "suggested")) {
        profiles[source] = decisionProfile(base, decision);
      }
    }
    return profiles;
  }

  async function detectSelectedProduction(batch: NonNullable<typeof batchPlan>, selectedProfile: DevelopmentNamingProfile, force = false, reuse = false) {
    if (!archive || (!autoProduction && !force)) return batch;
    setConfirmedDrafts(false);
    const base = withoutProductionYears(typeof selectedProfile === "string" ? defaultCustomProfile : selectedProfile);
    const groups = new Map<string, string[]>();
    for (const { source } of batch.moves) {
      const evidence = productionEvidence(source);
      if (!evidence) continue;
      groups.set(evidence.group, [...(groups.get(evidence.group) ?? []), source]);
    }
    const decisions: Record<string, ProductionDecision> = {};
    setPreview("Yapım türleri sağlayıcılardan kontrol ediliyor…", "progress");
    // Bound concurrent provider lookups; episodes of the same production share a lookup.
    const entries = [...groups.values()];
    for (let index = 0; index < entries.length; index += 3) {
      await Promise.all(entries.slice(index, index + 3).map(async sources => {
        const source = sources[0];
        const remembered = (reuse ? sources.map(name => productionDecisions[name]).find(decision => decision?.status === "manual") : undefined) ?? sources.map(readRememberedProduction).find(Boolean);
        const [tv, film] = remembered ? [undefined, undefined] : await Promise.all([
          lookupArchiveSeriesYears(batch.id, { automatic: true, sourceFile: source }).catch(() => undefined),
          lookupArchiveSeriesYears(batch.id, { automatic: true, movie: true, sourceFile: source }).catch(() => undefined),
        ]);
        const decision = remembered ?? resolveProduction(source, tv, film);
        sources.forEach(name => { decisions[name] = decision; });
      }));
    }
    setProductionDecisions(decisions);
    if (mayBeCollection(batch)) {
      try {
        const rows = await inspectNamingPlan(batch.id, true);
        const revised = await planCollection(batch, rows);
        setAnalysis({ id: revised?.id ?? batch.id, series: rows });
        if (revised) {
          // Existing verified collection mapping is retained; film conflicts must be reviewed.
          setProductionDecisions(Object.fromEntries(Object.entries(decisions).map(([source, decision]) => [source,
            decision.format === "movie" ? { status: "ambiguous", detail: "Film eşleşmesi ile arşiv sezonu çelişiyor." } : decision])));
          return revised;
        }
      } catch { /* preserve the original preview */ }
    }
    const profiles = profilesForMoves(batch.moves, decisions, base);
    let result = batch;
    if (Object.keys(profiles).length) {
      try {
        result = await replanNamingProfile(batch.id, base, profiles);
      } catch {
        // The previous target is not evidence that classification was applied successfully.
        for (const source of Object.keys(decisions)) {
          decisions[source] = { ...decisions[source], status: "unknown", detail: "Tür profili uygulanamadı; hedefi kontrol edin." };
        }
        setProductionDecisions({ ...decisions });
        setPreview("Yapım türü profilleri uygulanamadı. Eski hedefler korundu; kontrol gerekli.", "warning");
        return batch;
      }
    }
    const unique = new Set(Object.values(decisions).map(decision => decision.kind && `${decision.kind}|${decision.format}`));
    if (unique.size === 1 && Object.values(decisions)[0]?.kind) {
      const next = decisionProfile(base, Object.values(decisions)[0]);
      setCustomDraft(next); setCustomProfile(next);
    } else if (unique.size === 1 && entries.length === 1) {
      // Display a provisional layout only, never a confirmed classification.
      const next = asProduction(base, productionEvidence(entries[0][0])?.episode ? "Dizi" : "Film");
      setCustomDraft(next);
      if (next.kind !== base.kind) setCustomProfile(next);
    }
    const unresolved = Object.values(decisions).filter(decision => !["matched", "manual"].includes(decision.status)).length;
    if (entries.length) setPreview(unresolved ? `${unresolved} dosyanın yapım türü doğrulama bekliyor. Taslak hedefleri ve türleri kontrol edin.`
      : "Yapım türleri doğrulandı. Hedefleri kontrol edip onaylayın.", unresolved ? "warning" : "success");
    return result;
  }

  async function chooseProduction(source: string, choice: ProductionChoice) {
    if (!namingPlanId || pending) return;
    const decision = manualProduction(choice);
    const prior = productionDecisions[source];
    if (prior?.kind === decision.kind && prior.format === decision.format) decision.result = prior.result;
    const evidence = productionEvidence(source);
    const sources = plannedMoves.filter(move => productionEvidence(move.source)?.group === evidence?.group && productionEvidence(move.source));
    const next = { ...productionDecisions };
    sources.forEach(move => { next[move.source] = decision; });
    setAction("prepare");
    try {
      const base = { ...withoutProductionYears(customDraft), countryFolders: countryFoldersEnabled ? countryRoutes : {}, episodeTitles: appliedEpisodeTitles };
      const revised = await replanNamingProfile(namingPlanId, base, profilesForMoves(plannedMoves, next, base));
      setProductionDecisions(next); setConfirmedDrafts(false); setCollectionMapped([]);
      sources.forEach(move => rememberProduction(move.source, choice));
      if (revised.moves.length === 1) { setBatchPlan(undefined); setPlan({ ...revised.moves[0], id: revised.id, transfer: false }); }
      else { setPlan(undefined); setBatchPlan(revised); }
      setAnalysis(undefined); setEdit(undefined);
      setPreview(`${sources.length} dosya için ${choice} profili uygulandı.`, "success");
    } catch (error) { setPreview(errorMessage(error, "Yapım türü profili uygulanamadı."), "error"); }
    finally { setAction(undefined); }
  }

  async function removeCheckedRows() {
    if (!archiveBatchId || !checked.length || pending) return;
    const remaining = plannedMoves.filter((move) => !checked.includes(move.source));
    if (remaining.length === 0) {
      setBatchPlan(undefined);
      clearLookupInfo();
      setPreview("Plan temizlendi.");
      return;
    }
    setAction("prepare");
    try {
      const revised = await retainNamingPlanSources(archiveBatchId, remaining.map(({ source }) => source));
      if (revised.moves.length === 1) {
        setBatchPlan(undefined);
        setPlan({ ...revised.moves[0], id: revised.id, transfer: false });
      } else {
        setBatchPlan(revised);
      }
      setPreview("Plan güncellendi. Kalan dosyalar onay bekliyor.");
    } catch (error) {
      setPreview(errorMessage(error, "Dosyalar plandan çıkarılamadı."), "error");
    } finally {
      setAction(undefined);
    }
  }

  function buildEpisodeFilename(targetPath: string, episodeName: string): string | undefined {
    const target = targetPath.split(/[\\/]/).pop();
    if (!target) return undefined;
    const title = episodeName.replace(/[<>:"/\\|?*\u0000-\u001f]/g, " ").replace(/\s+/g, " ").trim();
    if (!title) return undefined;
    const separator = typeof effectiveProfile === "string" ? "." : effectiveProfile.separator;
    const formattedEpisode = separator === " " ? title : title.split(" ").join(separator);
    const extension = target.lastIndexOf(".");
    const stem = extension > 0 ? target.slice(0, extension) : target;
    const suffix = extension > 0 ? target.slice(extension) : "";
    const withTrailingTags = stem.match(/^(.*?S\d{1,2}E\d{1,3}(?:E\d{1,3})?)([.\s_\-∕∖]+)(.+)$/i);
    if (withTrailingTags) {
      const rest = withTrailingTags[3];
      const techMatch = rest.match(/(?:^|[.\s_\-∕∖])((?:\d{3,4}p|4K|8K|\d+bit|WEB(?:Rip|-?DL)?|BluRay|BDRip|HDTV|DVDRip|REMUX|x26[45]|H\.?26[45]|HEVC|AVC|AV1|AAC|AC3|EAC3|DDP|DTS|HDR|DoVi).*)$/i);
      const tail = techMatch ? techMatch[1] : rest;
      if (!techMatch && rest.toLowerCase().startsWith(formattedEpisode.toLowerCase())) {
        return `${withTrailingTags[1]}${separator}${rest}${suffix}`;
      }
      return `${withTrailingTags[1]}${separator}${formattedEpisode}${separator}${tail}${suffix}`;
    }
    return `${stem} - ${title}${suffix}`;
  }

  function proposeEpisodeName(source: string, episodeName: string) {
    if (!namingPlanId) return;
    const move = plannedMoves.find((entry) => entry.source === source);
    if (!move) return;
    const nextTarget = buildEpisodeFilename(move.target, episodeName);
    if (!nextTarget) return;
    setEdit({ id: namingPlanId, source, target: nextTarget });
    setPreview("Bölüm adı hedef düzenleyicisine aktarıldı. Onaylamak için Hedefi doğrula’ya basın.");
  }

  async function applyAllFoundEpisodes() {
    if (!namingPlanId || !visibleAnalysis || pending) return;
    const revisions: { source: string; target: string }[] = [];
    const titles: Record<string, string> = {};
    for (const row of visibleAnalysis) {
      if (!row.filename.episode_title) continue;
      const move = plannedMoves.find((m) => m.source === row.source);
      if (!move) continue;
      const nextName = buildEpisodeFilename(move.target, row.filename.episode_title);
      if (nextName) {
        revisions.push({ source: row.source, target: nextName });
        titles[row.source] = row.filename.episode_title;
      }
    }
    if (revisions.length === 0) return;
    setAction("revise");
    try {
      const revised = await reviseNamingTargetsBatch(namingPlanId, revisions);
      setAppliedEpisodeTitles((current) => ({ ...current, ...titles }));
      setAnalysis((current) => current?.id === namingPlanId ? { ...current, id: revised.id } : current);
      if (revised.moves.length === 1 && plan && !batchPlan) {
        setPlan({ ...revised.moves[0], id: revised.id, transfer: false });
      } else {
        setPlan(undefined);
        setBatchPlan(revised);
      }
      setEdit(undefined);
      setPreview(`${revisions.length} bölüm adı tüm hedeflere uygulandı. Taşımayı uygula ile kaydedebilirsiniz.`);
    } catch (error) {
      setPreview(errorMessage(error, "Bölüm adları toplu olarak uygulanamadı."), "error");
    } finally {
      setAction(undefined);
    }
  }

  async function liveReplan(
    nextProfile: DevelopmentNamingProfile,
    routes = countryFoldersEnabled ? countryRoutes : {},
    automatic = autoProduction,
  ) {
    if (!filePicker || !namingPlanId || pending || collectionMapped.length > 0) return;
    setAction("prepare");
    try {
      const baseProfile = typeof nextProfile === "string" ? customDraft : nextProfile;
      const episodeTitles = Object.fromEntries(plannedMoves.flatMap(({ source }) => (
        appliedEpisodeTitles[source] ? [[source, appliedEpisodeTitles[source]]] : []
      )));
      const payload = Object.keys(routes).length || Object.keys(episodeTitles).length
        ? { ...baseProfile, countryFolders: routes, episodeTitles } : nextProfile;
      const sourceProfiles = archive && automatic ? profilesForMoves(plannedMoves, productionDecisions, baseProfile) : undefined;
      const replanned = await replanNamingProfile(namingPlanId, payload, sourceProfiles);
      const files = new Set(replanned.moves.map(({ source }) => source));
      if (files.size === plannedMoves.length && plannedMoves.every(({ source }) => files.has(source))) {
        setAnalysis((current) => current?.id === namingPlanId ? { ...current, id: replanned.id } : current);
      }
      if (replanned.moves.length === 1 && plan && !batchPlan) {
        setPlan({ ...replanned.moves[0], id: replanned.id, transfer: false });
      } else {
        setPlan(undefined);
        setBatchPlan(replanned);
      }
      setEdit(undefined);
      setPreview("Yeni profil yüklü dosyalara canlı olarak uygulandı.");
      return true;
    } catch {
      // Keep current list intact if replan is unsupported in test mocks or all files already match.
    } finally {
      setAction(undefined);
    }
  }

  const pendingEpisodeRevisions = visibleAnalysis
    ? visibleAnalysis.flatMap((row) => {
        if (!row.filename.episode_title) return [];
        const move = plannedMoves.find((m) => m.source === row.source);
        if (!move) return [];
        const currentName = move.target.split(/[\\/]/).pop() ?? move.target;
        const nextName = buildEpisodeFilename(move.target, row.filename.episode_title);
        if (!nextName || nextName.toLowerCase() === currentName.toLowerCase()) return [];
        return [{ source: row.source, target: nextName }];
      })
    : [];
  const foundEpisodesCount = pendingEpisodeRevisions.length;
  const activeMoveNeedsEpisode = Boolean(
    activeMove &&
      foundEpisodeName &&
      (() => {
        const currentName = activeMove.target.split(/[\\/]/).pop() ?? activeMove.target;
        const nextName = buildEpisodeFilename(activeMove.target, foundEpisodeName);
        return Boolean(nextName && nextName.toLowerCase() !== currentName.toLowerCase());
      })(),
  );

  useEffect(() => {
    if (!filePicker || !active) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setEdit(undefined);
        setOnline(undefined);
        setTmdb(undefined);
      } else if (event.ctrlKey && event.key === "Enter" && !pending && !activeEdit && plannedMoves.length > 0) {
        event.preventDefault();
        void (batchPlan ? applyBatch() : apply());
      } else if (event.ctrlKey && event.key.toLowerCase() === "z" && lastMove && !pending) {
        const tag = (event.target as HTMLElement | null)?.tagName;
        if (tag !== "INPUT" && tag !== "TEXTAREA") {
          event.preventDefault();
          void undo(lastMove.id, lastMove.transfer);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  function proposeTmdbTitle(source: string, match: TmdbNamingMatch) {
    if (!namingPlanId) return;
    const move = plannedMoves.find((entry) => entry.source === source);
    const target = move?.target.split(/[\\/]/).pop();
    if (!target) return;
    const cleanTitle = match.title.replace(/[<>:"/\\|?*\u0000-\u001f]/g, " ").replace(/\s+/g, " ").trim();
    if (!cleanTitle) return;
    const separator = typeof effectiveProfile === "string" ? "." : effectiveProfile.separator;
    const yearParentheses = typeof effectiveProfile === "string"
      ? effectiveProfile === "movie"
      : effectiveProfile.yearParentheses;
    const formattedTitle = separator === " " ? cleanTitle : cleanTitle.split(" ").join(separator);
    const extension = target.lastIndexOf(".");
    const stem = extension > 0 ? target.slice(0, extension) : target;
    const suffix = extension > 0 ? target.slice(extension) : "";
    let proposed: string;
    if (series) {
      const episodeMatch = stem.match(/(?:^|[.\s_-])(S\d{1,2}E\d{1,3}(?:E\d{1,3})?.*)/i);
      proposed = episodeMatch
        ? `${formattedTitle}${separator}${episodeMatch[1]}${suffix}`
        : `${formattedTitle}${suffix}`;
    } else {
      const yearPart = match.year
        ? (yearParentheses ? `(${match.year})` : match.year)
        : "";
      const yearMatch = stem.match(/(?:^|[.\s_-])(?:\(?(?:19\d{2}|20\d{2})\)?)([.\s_-].*)?$/);
      if (yearMatch && yearPart) {
        const rest = yearMatch[1] ?? "";
        proposed = `${formattedTitle}${separator}${yearPart}${rest}${suffix}`;
      } else if (yearPart) {
        proposed = `${formattedTitle}${separator}${yearPart}${suffix}`;
      } else {
        proposed = `${formattedTitle}${suffix}`;
      }
    }
    setEdit({ id: namingPlanId, source, target: proposed });
    setPreview("TMDB adayı hedef düzenleyicisine aktarıldı. Hedefi doğrulayıp planı onaylayın.");
  }

  const targetFolders = new Map<string, Map<number | undefined, { name: string; source: string }[]>>();
  for (const move of archive ? plannedMoves : []) {
    const parts = move.target.split(/[\\/]/);
    const name = parts.pop() ?? move.target;
    const folder = parts.join("/");
    const season = extractArchiveSeason(move.target) ?? extractArchiveSeason(move.source);
    const seasons = targetFolders.get(folder) ?? new Map();
    const files = seasons.get(season) ?? [];
    files.push({ name, source: move.source });
    seasons.set(season, files);
    targetFolders.set(folder, seasons);
  }

  function errorMessage(error: unknown, fallback: string) {
    return typeof error === "object" && error !== null && "message" in error
      ? String(error.message)
      : fallback;
  }

  function clearLookupInfo(commit = true): CustomNamingProfile | undefined {
    setCollapsedSeasons([]);
    if (commit) {
      setProductionDecisions({});
      setConfirmedDrafts(false);
      setMatchedShow(undefined);
      setYearCandidates([]);
      setImdbIdInput("");
      setCountryCategory(undefined);
      setCountryMatchSources([]);
      setCountryRoutes({});
      setAppliedEpisodeTitles({});
    }
    const hasYears = Boolean(
      customDraft.seasonYearMap
      || customDraft.seriesFirstYear?.trim()
      || customDraft.seriesLastYear?.trim()
      || customDraft.seasonFirstYear?.trim()
      || customDraft.seasonLastYear?.trim(),
    );
    if (!hasYears) {
      if (commit) setCustomProfile((previous) => previous && withoutProductionYears(previous));
      return undefined;
    }
    const cleared = withoutProductionYears(customDraft);
    if (commit) {
      setCustomDraft(cleared);
      setCustomProfile((previous) => previous && withoutProductionYears(previous));
    }
    return cleared;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    const choice = submitter instanceof HTMLButtonElement ? submitter.value : "";
    const prepare = choice === "prepare" || choice === "transfer";
    const replacesBatch = filePicker && choice === "batch";
    const appendTo = archive && choice === "append" && !plan?.transfer ? namingPlanId : undefined;
    if (choice === "append" && !appendTo) return;
    let planProfile: DevelopmentNamingProfile = effectiveProfile;
    if (filePicker && !appendTo) {
      const cleared = clearLookupInfo(!replacesBatch);
      if (archive) planProfile = cleared ?? customDraft;
      else if (cleared && customProfile) planProfile = cleared;
    }
    setAction(choice === "batch" || choice === "append" ? "batchPrepare" : prepare ? "prepare" : "preview");
    setPreview("");
    if (!appendTo && !replacesBatch) {
      setPlan(undefined);
      setBatchPlan(undefined);
    }
    try {
      if (filePicker && choice === "folder") {
        const batch = await detectSelectedProduction(await prepareSelectedFolder(planProfile, archive && autoProduction), planProfile);
        setCollectionMapped([]);
        if (batch.moves.length === 1) {
          setBatchPlan(undefined);
          setPlan({ ...batch.moves[0], id: batch.id, transfer: false });
        } else {
          setPlan(undefined);
          setBatchPlan(batch);
        }
      } else if (filePicker && (choice === "batch" || choice === "append")) {
        let batch = await prepareSelectedBatch(planProfile, appendTo, archive && autoProduction);
        if (replacesBatch) {
          clearLookupInfo();
          setSelectedSource(undefined);
          setCollectionMapped([]);
          batch = await detectSelectedProduction(batch, planProfile);
        } else if (appendTo && autoProduction) {
          batch = await detectSelectedProduction(batch, planProfile, false, true);
        }
        if (batch.moves.length === 1) {
          setBatchPlan(undefined);
          setPlan({ ...batch.moves[0], id: batch.id, transfer: false });
        } else {
          setPlan(undefined);
          setBatchPlan(batch);
        }
      } else if (filePicker && choice === "transfer") {
        const prepared = await prepareSelectedTransfer(planProfile);
        setTransferUsed(true);
        setPlan({ ...prepared, transfer: true });
      } else if (filePicker) {
        const selected = await prepareSelectedRename(planProfile, archive && autoProduction);
        const batch = await detectSelectedProduction({ id: selected.id, moves: [selected] }, planProfile);
        setPlan({ ...batch.moves[0], id: batch.id, transfer: false });
      } else if (prepare) {
        const transfer = choice === "transfer";
        const prepared = await (transfer
          ? prepareDevelopmentTransfer(filename, effectiveProfile)
          : prepareDevelopmentRename(filename, effectiveProfile));
        setPlan({ ...prepared, transfer });
      } else {
        setPreview(await previewDevelopmentName(filename, effectiveProfile));
      }
    } catch (error) {
      setPreview(errorMessage(error, prepare || choice === "batch" || choice === "append" ? "Taşıma planı hazırlanamadı." : "Hedef ad oluşturulamadı."), "error");
    } finally {
      setAction(undefined);
    }
  }

  async function previewDropped(id: number) {
    setAction("prepare");
    setPreview("");
    const clearedDrop = clearLookupInfo(false);
    const dropProfile: DevelopmentNamingProfile = archive ? clearedDrop ?? customDraft : clearedDrop && customProfile ? clearedDrop : effectiveProfile;
    try {
      const result = await prepareDroppedRename(id, dropProfile, undefined, archive && autoProduction);
      clearLookupInfo();
      setSelectedSource(undefined);
      setCollectionMapped([]);
      const batch = await detectSelectedProduction(result.kind === "single"
        ? { id: result.plan.id, moves: [result.plan] } : result.plan, dropProfile);
      if (batch.moves.length === 1) {
        setBatchPlan(undefined);
        setPlan({ ...batch.moves[0], id: batch.id, transfer: false });
      } else {
        setPlan(undefined);
        setBatchPlan(batch);
      }
    } catch (error) {
      setPreview(errorMessage(error, "Bırakılan dosyalar önizlenemedi."), "error");
    } finally {
      setAction(undefined);
    }
  }

  function productionSources(source: string | undefined, movie: boolean) {
    if (!source) return [];
    const basename = (name: string) => (name.split(/[\\/]/).pop() ?? name).replace(/\.[^.]+$/, "").toLowerCase();
    const stem = basename(source);
    const seriesKey = (name: string) => basename(name).split(/(?:^|[^a-z0-9])(?:s\d{1,2}e\d{1,3}|\d{1,2}x\d{1,3})(?!\d)/i)[0]
      .replace(/[^\p{L}\p{N}]/gu, "");
    const key = seriesKey(source);
    return plannedMoves.filter((move) => {
      if (move.source === source) return true;
      if (movie) return !plannedProduction(move.source) &&
        (basename(move.source) === stem || basename(move.source).startsWith(stem + "."));
      return Boolean(key) && seriesKey(move.source) === key;
    }).map((move) => move.source);
  }

  function routesForCategory(category: ArchiveCountryCategory | undefined, sources: string[]) {
    const updated = { ...countryRoutes };
    for (const source of sources) {
      if (category) updated[source] = category;
      else delete updated[source];
    }
    return updated;
  }

  async function routeCountryPlan(routes: Record<string, ArchiveCountryCategory>) {
    if (!namingPlanId) return true;
    const revisions = plannedMoves.flatMap(({ source, target }) => {
      const old = countryRoutes[source];
      const next = routes[source];
      if (old === next) return [];
      const relative = target.replace(/\\/g, "/");
      const base = old && relative.startsWith(`${old}/`) ? relative.slice(old.length + 1) : relative;
      return [{ source, target: next ? `${next}/${base}` : base }];
    });
    if (revisions.length) {
      const revised = await reviseNamingTargetsBatch(namingPlanId, revisions, true);
      if (revised.moves.length === 1 && plan && !batchPlan) {
        setPlan({ ...revised.moves[0], id: revised.id, transfer: false });
      } else {
        setPlan(undefined);
        setBatchPlan(revised);
      }
      setAnalysis((current) => current?.id === namingPlanId ? { ...current, id: revised.id } : current);
    }
    setCountryRoutes(routes);
    return true;
  }

  async function changeCountryFolder(enabled: boolean, category: ArchiveCountryCategory | undefined) {
    if (pending) return;
    const sources = activeMove && countryMatchSources.includes(activeMove.source) ? countryMatchSources
      : productionSources(activeMove?.source, !series);
    const routes = enabled ? routesForCategory(category, sources) : {};
    setAction("lookup");
    try {
      await routeCountryPlan(routes);
      setCountryFoldersEnabled(enabled);
      setCountryCategory(category);
      saveCountryFoldersEnabled(enabled);
    } catch (error) {
      setPreview(errorMessage(error, "Ülke klasörü plana uygulanamadı."), "error");
    } finally { setAction(undefined); }
  }

  async function lookupProductionYears(candidate?: YearLookupCandidateDto) {
    if (!namingPlanId || pending) return;
    const source = selectedSource ?? plannedMoves[0]?.source;
    const types = new Set(plannedMoves.map((move) => plannedProduction(move.source)).filter(Boolean));
    const sourceDecision = source ? productionDecisions[source] : undefined;
    const movie = candidate ? candidate.source === "tmdbMovie" : autoProduction && sourceDecision?.format ? sourceDecision.format === "movie" : types.size > 1 && source ? plannedProduction(source) === "Film" : !series;
    setAction("lookup");
    setYearCandidates([]);
    setMatchedShow(undefined);
    setPreview("Yapım bilgileri alınıyor…");
    try {
      const res: ArchiveSeriesYearsDto = await lookupArchiveSeriesYears(namingPlanId, {
        movie,
        sourceFile: autoProduction || movie || types.size > 1 ? source : undefined,
        selectedSource: candidate?.source,
        selectedId: candidate?.id,
        imdbId: candidate ? undefined : imdbIdInput.trim() || undefined,
      });
      if (!res.seriesFirstYear && res.candidates?.length) {
        setYearCandidates(res.candidates);
        setPreview(`${res.matchedTitle} için ${res.candidates.length} aday bulundu. Doğru yapımı seçin.`);
        return;
      }
      const years = res.seriesFirstYear === res.seriesLastYear ? res.seriesFirstYear
        : res.seriesLastYear === "–" ? `${res.seriesFirstYear} –`
          : `${res.seriesFirstYear}–${res.seriesLastYear}`;
      setMatchedShow({
        title: res.matchedTitle, years, posterUrl: res.posterUrl, countries: res.productionCountries ?? [],
        detail: res.detail ?? "", overview: res.overview ?? "",
        episodeMatch: !movie && res.provider && res.providerId && source
          ? { provider: res.provider, id: res.providerId, source } : undefined,
      });
      const matchedSources = productionSources(source, movie);
      const category = (source && countryMatchSources.includes(source) && countryRoutes[source])
        || suggestedCountryCategory(res.productionCountries ?? []);
      const routes = countryFoldersEnabled ? routesForCategory(category, matchedSources) : {};
      setCountryMatchSources(matchedSources);
      setCountryCategory(category);
      if (archive && autoProduction && source && res.productionKind && res.provider && res.providerId && res.seriesFirstYear) {
        const decision: ProductionDecision = candidate || imdbIdInput.trim() ? {
          kind: res.productionKind, format: movie ? "movie" : "series", status: res.classificationEvidence ? "manual" : "suggested", detail: `Seçilen yapım: ${res.matchedTitle} (${res.seriesFirstYear})`, result: res,
        } : resolveProduction(source, movie ? undefined : res, movie ? res : undefined);
        // Explicit identity selection may resolve an ambiguous provider result; a mere lookup cannot.
        if (decision.kind && (candidate || imdbIdInput.trim() || sourceDecision?.status !== "ambiguous")) {
          const next = { ...productionDecisions };
          const group = productionEvidence(source)?.group;
          plannedMoves.filter(move => group && productionEvidence(move.source)?.group === group).forEach(move => { next[move.source] = decision; });
          const base = { ...withoutProductionYears(customDraft), countryFolders: routes, episodeTitles: appliedEpisodeTitles };
          const revised = await replanNamingProfile(namingPlanId, base, profilesForMoves(plannedMoves, next, base));
          setProductionDecisions(next); setCountryRoutes(routes); setCollectionMapped([]);
          if (revised.moves.length === 1) { setBatchPlan(undefined); setPlan({ ...revised.moves[0], id: revised.id, transfer: false }); }
          else { setPlan(undefined); setBatchPlan(revised); }
          if (decision.status === "manual") {
            const choice = choiceForDecision(decision); if (choice) rememberProduction(source, choice);
          }
          if (plannedMoves.filter(move => productionEvidence(move.source)).every(move => productionEvidence(move.source)?.group === group)) {
            const selected = decisionProfile(base, decision); setCustomDraft(selected); setCustomProfile(selected);
          }
          setPreview(`${res.matchedTitle} (${years}) bilgileri alındı.`, "success");
          return;
        }
        await routeCountryPlan(routes);
        setPreview("Yapım bilgileri alındı; çelişkili türü karttan doğrulayın.", "warning");
        return;
      }
      if (!res.seriesFirstYear || types.size > 1 || (movie && plannedMoves.length > 1)) {
        await routeCountryPlan(routes);
        setPreview(`${res.matchedTitle}${years ? ` (${years})` : ""} bilgileri gösteriliyor.`);
        return;
      }
      const seasonKey = [source, ...plannedMoves.map((move) => move.source)]
        .flatMap((name) => {
          const m = name?.match(/(?:^|[^a-z0-9])(?:s(\d{1,2})[\s._-]*e\d{1,3}|(\d{1,2})x\d{1,3}|(?:season|sezon)[\s._-]*(\d{1,2}))(?:[^0-9]|$)/i);
          return m ? [String(Number(m[1] ?? m[2] ?? m[3]))] : [];
        }).find((key) => Boolean(res.seasonYears[key]));
      const defaultSeason = seasonKey ?? Object.keys(res.seasonYears).sort((a, b) => Number(a) - Number(b))[0];
      const seasonYears = res.seasonYears[defaultSeason] ?? [res.seriesFirstYear, res.seriesFirstYear];
      const nextDraft: CustomNamingProfile = {
        ...customDraft,
        seriesFirstYear: res.seriesFirstYear,
        seriesLastYear: res.seriesLastYear,
        seasonFirstYear: movie ? "" : seasonYears[0],
        seasonLastYear: movie ? "" : seasonYears[1],
        seasonYearMap: movie ? undefined : res.seasonYears,
      };
      setCustomDraft(nextDraft);
      setCustomProfile(nextDraft);
      const applied = await liveReplan(nextDraft, routes);
      if (applied) setCountryRoutes(routes);
      else await routeCountryPlan(routes);
      setPreview(`${res.matchedTitle} (${years}) bilgileri alındı.`);
    } catch (error) {
      setPreview(errorMessage(error, "Yapım bilgileri bulunamadı."), "error");
    } finally {
      setAction(undefined);
    }
  }

  async function previewSidecars() {
    if (!namingPlanId || pending) return;
    setAction("prepare");
    try {
      const revised = await addNamingSidecars(namingPlanId);
      setPlan(undefined);
      setBatchPlan(revised);
      setPreview("Eş altyazılar plana eklendi. Kaynak ve hedefleri kontrol edip onayla.");
    } catch (error) {
      setPreview(errorMessage(error, "Eş altyazılar plana eklenemedi."), "error");
    } finally {
      setAction(undefined);
    }
  }

  async function apply() {
    if (!plan || pending || productionApprovalRequired) return;
    setAction("apply");
    setPreview("");
    try {
      const applied = await (plan.transfer
        ? applyDevelopmentTransfer(plan.id)
        : applyDevelopmentRename(plan.id, syncInternalTitle));
      setLastMove({ ...applied, warnings: "warnings" in applied && Array.isArray(applied.warnings) ? applied.warnings : [], transfer: plan.transfer });
      setHasOutputFolder(true);
      const warnings = "warnings" in applied && Array.isArray(applied.warnings) ? applied.warnings : [];
      setPreview([`Dosya taşındı · ${applied.target}`, ...warnings].join(" · "), warnings.length ? "warning" : "success");
      clearLookupInfo();
      if (history) await readHistory();
    } catch (error) {
      setPreview(errorMessage(error, "Taşıma tamamlanamadı."), "error");
    } finally {
      setPlan(undefined);
      setAction(undefined);
    }
  }

  async function undo(id: string, transfer = false) {
    if (pending) return;
    setAction("undo");
    setPreview("");
    try {
      const source = await (transfer ? undoDevelopmentTransfer(id) : undoDevelopmentRename(id));
      setPreview("Dosya geri taşındı · " + source, "success");
      if (lastMove?.id === id) setLastMove(undefined);
      if (history) await readHistory();
    } catch (error) {
      setPreview(errorMessage(error, "Geri alma tamamlanamadı."), "error");
      if (typeof error !== "object" || error === null ||
          !("retryable" in error) || error.retryable !== true) {
        if (lastMove?.id === id) setLastMove(undefined);
      }
    } finally {
      setAction(undefined);
    }
  }

  async function prepareBatch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPreview("");
    setPlan(undefined);
    setBatchPlan(undefined);
    const filenames = batchInput.split(/\r?\n/).filter((name) => name.trim().length > 0);
    if (filenames.length < 2 || filenames.length > 20) {
      setPreview("Her satıra bir ad yazarak 2–20 dosya girin.", "warning");
      return;
    }
    setAction("batchPrepare");
    try {
      setBatchPlan(await prepareDevelopmentBatch(filenames, profile));
    } catch (error) {
      setPreview(errorMessage(error, "Toplu taşıma planı hazırlanamadı."), "error");
    } finally {
      setAction(undefined);
    }
  }

  async function applyBatch() {
    if (!batchPlan || pending || productionApprovalRequired) return;
    setAction("batchApply");
    setPreview("");
    try {
      const { count, warnings } = await applyDevelopmentBatch(batchPlan.id, syncInternalTitle);
      setPreview([`${count} dosya taşındı.`, ...warnings].join(" · "), warnings.length ? "warning" : "success");
      setLastMove(undefined);
      clearLookupInfo();
      setHasOutputFolder(true);
      if (history) await readHistory();
    } catch (error) {
      setPreview(errorMessage(error, "Toplu taşıma tamamlanamadı."), "error");
      if (history) await readHistory();
    } finally {
      setBatchPlan(undefined);
      setAction(undefined);
    }
  }

  async function readHistory() {
    setHistoryError("");
    try {
      const [renames, transfers] = await Promise.all([
        listDevelopmentRenameHistory(),
        filePicker && !transferUsed ? Promise.resolve([]) : listDevelopmentRenameHistory(true),
      ]);
      setHistory([
        ...renames.map((entry) => ({ ...entry, transfer: false })),
        ...transfers.map((entry) => ({ ...entry, transfer: true })),
      ]);
    } catch (error) {
      setHistoryError(errorMessage(error, "Taşıma geçmişi okunamadı."));
    }
  }

  async function showHistory() {
    if (filePicker && (history !== undefined || historyError)) {
      setHistory(undefined);
      setHistoryError("");
      return;
    }
    setAction("history");
    await readHistory();
    setAction(undefined);
  }

  async function resume(id: string, resumeUndo: boolean) {
    if (pending) return;
    setAction("apply");
    setPreview("");
    try {
      const path = await resumeDevelopmentTransfer(id);
      setPreview((resumeUndo ? "Geri alma tamamlandı · " : "Taşıma tamamlandı · ") + path, "success");
    } catch (error) {
      setPreview(errorMessage(error, "Taşıma tamamlanamadı."), "error");
    } finally {
      await readHistory();
      setAction(undefined);
    }
  }

  const activeSampleName = `${activeMove?.target.split(/[\\/]/).pop() ?? ""} ${activeMove?.source.split(/[\\/]/).pop() ?? ""}`.trim();
  const detectedMissingFields = (() => {
    if (!activeSampleName) return [] as string[];
    const missing: string[] = [];
    const sourceParts = activeMove?.source.split(/[\\/]/) ?? [];
    const sourceLabels = [activeSampleName, sourceParts[sourceParts.length - 2] ?? ""];
    const sourcePattern = /(?:^|[^a-z0-9])(?:WEB(?:[ ._-]?(?:DL|Rip))?|Blu[ ._-]?Ray|BDRip|BRRip|HDTV|DVDRip|REMUX)(?![a-z0-9])/i;
    if (!sourceLabels.some((label) => sourcePattern.test(label))) missing.push("source");
    if (![activeMove?.source ?? "", activeMove?.target ?? ""].some(hasReleaseGroup)) missing.push("group");
    if (!/\b(19|20)\d{2}\b/.test(activeSampleName)) missing.push("year");
    if (!/\b(\d{3,4}p|4K|8K)\b/i.test(activeSampleName)) missing.push("resolution");
    if (!/\b((?:8|10|12)bit)\b/i.test(activeSampleName)) missing.push("bit");
    if (!/\b([257]\.1|\d{1,2}CH)\b/i.test(activeSampleName)) missing.push("channels");
    if (!/\b(x26[45]|H\.?26[45]|HEVC|AVC|AV1|VP9)\b/i.test(activeSampleName)) missing.push("codec");
    return missing;
  })();
  const blockingMissingLabels = (() => {
    if (!customProfile || plannedMoves.length === 0 || collectionMapped.length > 0) return [] as string[];
    const labels: Record<string, string> = {
      source: "Kaynak",
      group: "Yayıncı",
      year: "Yayın yılı",
      resolution: "Çözünürlük",
      bit: "Bit derinliği",
      channels: "Ses kanalı",
      codec: "Kodek",
    };
    const missing = (customProfile.fields ?? [])
      .filter((id) => detectedMissingFields.includes(id) && !(customProfile.fallbackFields?.[id]?.trim()))
      .map((id) => labels[id] ?? id);
    const needsFolderYear =
      (customProfile.folder === "Mini dizi / tek sezon / belgesel" || customProfile.folder === "Özel Arşiv Formatım") &&
      customProfile.includeSeriesFolder !== false;
    const hasSeriesYear =
      /^[1-9]\d{3}$/.test((customProfile.seriesFirstYear ?? "").trim()) ||
      /\b(19|20)\d{2}\b/.test(activeSampleName);
    if (needsFolderYear && !hasSeriesYear) {
      missing.push("Klasör yılı (Başlangıç yılı / TVmaze)");
    }
    return missing;
  })();

  return (
    <section
      className={filePicker ? "naming-preview release-naming-workspace" : "naming-preview"}
      aria-labelledby={!filePicker ? "naming-preview-title" : undefined}
      aria-label={filePicker ? (archive ? "Arşiv taşıma planı" : "İsimlendirme tasarımcısı") : undefined}
    >
      {!filePicker && <h2 id="naming-preview-title">Adlandırma önizlemesi</h2>}
      <form onSubmit={submit} className={filePicker ? "release-naming-form" : undefined}>
        {!filePicker && <label>
          Dosya adı
          <input
            value={filename}
            required
            maxLength={240}
            disabled={pending}
            onChange={(event) => {
              setFilename(event.target.value);
              setPreview("");
              setPlan(undefined);
            }}
          />
        </label>}
        <NamingProfileSidebar
          filePicker={filePicker}
          archive={archive}
          pending={pending}
          optionsOpen={optionsOpen}
          profile={profile}
          customProfile={customProfile}
          customDraft={customDraft}
          autoProduction={archive ? autoProduction : undefined}
          onAutoProduction={archive ? () => {
            setAutoProduction(true); setConfirmedDrafts(false);
            if (namingPlanId && !pending) {
              setAction("prepare");
              setCollectionMapped([]);
              void detectSelectedProduction({ id: namingPlanId, moves: plannedMoves }, customDraft, true).then(revised => {
                if (revised.moves.length === 1) { setBatchPlan(undefined); setPlan({ ...revised.moves[0], id: revised.id, transfer: false }); }
                else { setPlan(undefined); setBatchPlan(revised); }
              }).catch(error => setPreview(errorMessage(error, "Yapım türleri yeniden denetlenemedi."), "error")).finally(() => setAction(undefined));
            }
          } : undefined}
          presets={presets}
          selectedPresetName={selectedPresetName}
          presetNameInput={presetNameInput}
          onToggleOptions={() => setOptionsOpen((value) => !value)}
          onSelectProfileValue={(val) => {
            if (val === "custom") {
              setSelectedPresetName(undefined);
              return;
            }
            if (val === "seriesFlat") {
              setSelectedPresetName(undefined);
              const flat: CustomNamingProfile = { ...defaultCustomProfile, folder: "Klasörleme yok" };
              setCustomDraft(flat);
              setCustomProfile(flat);
              try { storeProfile(flat); } catch { /* ignore */ }
              void liveReplan(flat);
              return;
            }
            if (val.startsWith("preset:")) {
              const found = presets.find((p) => `preset:${p.name}` === val);
              if (found) {
                setSelectedPresetName(found.name);
                const presetProfile = archive ? { ...withoutProductionYears(found.profile),
                  seriesFirstYear: customDraft.seriesFirstYear, seriesLastYear: customDraft.seriesLastYear,
                  seasonFirstYear: customDraft.seasonFirstYear, seasonLastYear: customDraft.seasonLastYear,
                  seasonYearMap: customDraft.seasonYearMap,
                } : found.profile;
                setCustomDraft(presetProfile);
                setCustomProfile(presetProfile);
                try { storeProfile(presetProfile); } catch { /* ignore */ }
                void liveReplan(presetProfile);
              }
              return;
            }
            setSelectedPresetName(undefined);
            if (filePicker) {
              try { localStorage.removeItem(profileKey); } catch { /* keep the in-session choice */ }
            }
            const nextBuiltIn = val === "movie" ? "movie" : "seriesCompact";
            setProfile(nextBuiltIn);
            setCustomProfile(undefined);
            setPreview("");
            if (filePicker && namingPlanId) {
              void liveReplan(nextBuiltIn);
            } else {
              setPlan(undefined);
              setBatchPlan(undefined);
            }
          }}
          onChangeDraft={setCustomDraft}
          onReorderOrToggleFields={(updated, explicitKind) => {
            setCustomDraft(updated);
            setCustomProfile(updated);
            if (archive && explicitKind) {
              if (!namingPlanId) { setAutoProduction(false); return; }
              void liveReplan(updated, undefined, false).then(applied => {
                if (applied) { setAutoProduction(false); setProductionDecisions({}); setConfirmedDrafts(false); }
              });
            } else void liveReplan(updated);
          }}
          onApplyProfile={() => {
            if (archive && customDraft.kind === "Dizi" && customDraft.folder === "Özel Arşiv Formatım") {
              const ranges = [
                [customDraft.includeSeriesFolder, customDraft.seriesFirstYear, customDraft.seriesLastYear],
                [customDraft.includeSeasonFolder, customDraft.seasonFirstYear, customDraft.seasonLastYear],
              ] as const;
              if (ranges.some(([enabled, first, last]) => enabled !== false &&
                (!first || !/^[1-9][0-9]{3}$/.test(first) || Boolean(last && (!/^[1-9][0-9]{3}$/.test(last) || last < first))))) {
                setPreview("Etkin klasör katmanlarının başlangıç yılını ve varsa bitiş yılını kontrol edin.", "warning");
                return;
              }
            }
            setCustomProfile(customDraft);
            try {
              storeProfile(customDraft);
              setPreview(`Özel profil kaydedildi: ${customDraft.kind} · ${customDraft.folder}`);
            } catch {
              setPreview("Özel profil bu oturumda etkin. Kalıcı olarak kaydedilemedi.", "warning");
            }
            if (namingPlanId) {
              void liveReplan(customDraft);
            }
          }}
          onChangePresetName={setPresetNameInput}
          canAutoFillYears={Boolean(namingPlanId)}
          missingFields={detectedMissingFields}
          imdbIdInput={imdbIdInput}
          onChangeImdbId={setImdbIdInput}
          yearCandidates={yearCandidates}
          matchedShow={matchedShow}
          previewProductionTitle={activeMove && (
            visibleAnalysis?.find((row) => row.source === activeMove.source)?.filename.title ||
            archiveTitleFromSource(activeMove.source)
          )}
          previewSeason={activeMove && (extractArchiveSeason(activeMove.target) ?? extractArchiveSeason(activeMove.source))}
          countryFoldersEnabled={countryFoldersEnabled}
          countryCategory={countryCategory}
          onCountryFoldersEnabled={(enabled) => void changeCountryFolder(enabled, countryCategory)}
          onCountryCategory={(category) => void changeCountryFolder(countryFoldersEnabled, category)}
          onSelectYearCandidate={(candidate) => void lookupProductionYears(candidate)}
          onAutoFillYears={() => void lookupProductionYears()}
          onSavePreset={() => {
            const name = presetNameInput.trim();
            if (!name) return;
            const nextPresets = [...presets.filter((p) => p.name !== name), { name, profile: archive ? withoutProductionYears(customDraft) : customDraft }];
            setPresets(nextPresets);
            setSelectedPresetName(name);
            setPresetNameInput("");
            try { localStorage.setItem(PRESETS_KEY, JSON.stringify(nextPresets)); } catch { /* ignore */ }
            void saveNamingPresets(nextPresets).catch(() => { /* localStorage backup remains */ });
            setPreview(`Profil şablonu kaydedildi: ${name}`);
          }}
          onDeletePreset={(name) => {
            const nextPresets = presets.filter((p) => p.name !== name);
            setPresets(nextPresets);
            if (selectedPresetName === name) setSelectedPresetName(undefined);
            try { localStorage.setItem(PRESETS_KEY, JSON.stringify(nextPresets)); } catch { /* ignore */ }
            void saveNamingPresets(nextPresets).catch(() => { /* localStorage backup remains */ });
            setPreview(`Kayıtlı profil silindi: ${name}`);
          }}
        />
        <div className={filePicker ? `archive-top-bar${unified ? " archive-action-bar" : ""}` : "naming-preview-actions"}>
          {filePicker ? (
            <>
              <div className={`archive-top-left${unified ? " archive-action-group" : ""}`}>
                <button className="release-primary" type="submit" value="batch" disabled={pending}>
                  <FolderOpen size={14} aria-hidden="true" /> {archive && namingPlanId ? "Dosyaları değiştir" : "Dosya Seç"}
                </button>
                {archive && namingPlanId && !plan?.transfer && (
                  <button type="submit" value="append" disabled={pending}>
                    <FilePlus2 size={14} aria-hidden="true" /> Listeye ekle
                  </button>
                )}
                {(!archive || unified) && (
                  <button type="button" aria-label="Bölüm ve teknik bilgileri bul" title="Bölüm ve teknik bilgileri bul" disabled={pending || !namingPlanId}
                    onClick={() => void inspectPlan()}>
                    <Sparkles size={13} aria-hidden="true" /> Bilgi Bul
                  </button>
                )}
                <details className="mkv-tools-menu archive-tools-menu">
                  <summary><Settings2 size={14} aria-hidden="true" /> Araçlar ▾</summary>
                  <div className="mkv-tools-popover archive-tools-popover">
                    <button type="submit" value="transfer" disabled={pending}>
                      <FolderInput size={14} aria-hidden="true" /> Hedef klasöre taşı
                    </button>
                    <button type="button" disabled={pending} onClick={showHistory}>
                      <History size={14} aria-hidden="true" /> Taşıma geçmişini göster
                    </button>
                    {namingPlanId && (
                      <button type="button" disabled={pending} onClick={() => void previewSidecars()}>
                        <Subtitles size={14} aria-hidden="true" /> Eş altyazıları plana ekle
                      </button>
                    )}
                    {(!archive || unified) && (
                      <>
                        <button className={activeMoveNeedsEpisode && foundEpisodesCount < 2 ? "release-primary" : undefined} type="button"
                          disabled={pending || !namingPlanId || !activeMove || !activeMoveNeedsEpisode}
                          onClick={() => activeMove && foundEpisodeName && proposeEpisodeName(activeMove.source, foundEpisodeName)}>
                          <Tag size={14} aria-hidden="true" /> Bölüm adını hedefe ekle
                        </button>
                        <button type="button" disabled={pending || !namingPlanId || !activeMove}
                          aria-label={activeMove ? `Çevrimiçi ara: ${activeMove.source}` : "TVmaze / IMDb sorgula"}
                          onClick={() => activeMove && void lookupOnline(activeMove.source)}>
                          <Search size={14} aria-hidden="true" /> TVmaze / IMDb sorgula
                        </button>
                        <button type="button" disabled={pending || !namingPlanId || !activeMove}
                          aria-label={activeMove ? `TMDB'de ara: ${activeMove.source}` : "TMDB'de ara"}
                          onClick={() => activeMove && void lookupTmdb(activeMove.source)}>
                          <Film size={14} aria-hidden="true" /> TMDB’de ara
                        </button>
                      </>
                    )}
                  </div>
                </details>
              </div>
            </>
          ) : (
            <>
              <button type="submit" disabled={pending}>Hedef adı göster</button>
              <button type="submit" value="prepare" disabled={pending}>Taşıma planını hazırla</button>
              <button type="submit" value="transfer" disabled={pending}>İkinci klasöre taşıma planı</button>
            </>
          )}
        </div>
      </form>
      {!filePicker && plan && (
        <div className="rename-plan">
          {plan.transfer && <p>Hedef: yapılandırılmış ikinci klasör</p>}
          <p>{plan.source} → {plan.target}</p>
          <button type="button" disabled={pending} onClick={apply}>Taşımayı uygula</button>
        </div>
      )}
      {!filePicker && <form className="rename-plan" onSubmit={prepareBatch}>
        <label>
          Dosya adları (her satıra bir ad)
          <textarea value={batchInput} rows={3} maxLength={5000} disabled={pending}
            onChange={(event) => { setBatchInput(event.target.value); setBatchPlan(undefined); }} />
        </label>
        <button type="submit" disabled={pending}>Toplu taşıma planını hazırla</button>
      </form>}
      {!filePicker && batchPlan && (
        <div className="rename-plan">
          <ul aria-label="Toplu taşıma planı">
            {batchPlan.moves.map((move) => <li key={move.source}>{move.source} → {move.target}</li>)}
          </ul>
          <button type="button" disabled={pending} onClick={applyBatch}>Toplu taşımayı uygula</button>
        </div>
      )}
      {filePicker && <div className={archive ? "archive-move-grid" : "naming-move-grid"}>
        {(!archive || archiveView === "files") && <section className="release-data-panel naming-file-panel" aria-label={archive ? "Taşınacak dosyalar" : "Dosyalarınız"}>
          <div className="naming-panel-head">
            <h2>Dosya Planı <span className="naming-count-pill">{plannedMoves.length} dosya</span></h2>
            {archive && (
              <nav className="mkv-filter-seg" aria-label="Arşiv görünümü">
                <button type="button" className={archiveView === "files" ? "is-active" : undefined} aria-pressed={archiveView === "files"} onClick={() => setArchiveView("files")}>
                  <ListVideo size={13} aria-hidden="true" /> Liste
                </button>
                <button type="button" className={archiveView === "tree" ? "is-active" : undefined} aria-pressed={archiveView === "tree"} onClick={() => setArchiveView("tree")}>
                  <FolderTree size={13} aria-hidden="true" /> Klasör Ağacı ({targetFolders.size})
                </button>
              </nav>
            )}
          </div>
          {plan?.transfer && <p className="naming-transfer-note">Hedef: seçilen ikinci klasör</p>}
          {filePicker && active && <NativeDrop hint="Adlandırmak için video, klasör, ZIP veya RAR bırakın."
            action="Bırakılan dosyaları önizle" disabled={pending} hidden={Boolean(plan || batchPlan)}
            onChoose={(drop) => void previewDropped(drop.id)} />}
          {(!archive || unified) && foundEpisodesCount >= 2 && (
            <FeedbackNotice as="div" tone="success">
              <span>✓ {foundEpisodesCount} dosya için yeni bölüm adı bulundu. Tek tıkla tüm hedeflere uygulayabilirsiniz.</span>
              <button className="release-primary" type="button" disabled={pending}
                onClick={() => void applyAllFoundEpisodes()}>
                Tüm bölüm adlarını uygula ({foundEpisodesCount})
              </button>
            </FeedbackNotice>
          )}
          <div className="naming-table-scroll" ref={fileListRef}>
          <table className="naming-card-table">
            <thead className="sr-only"><tr>{archiveBatchId && <th>Seç</th>}<th>Mevcut dosya</th><th>Yeni konum / hedef</th><th>İşlemler</th></tr></thead>
            <tbody>{(() => {
              const seasonCounts = new Map<string, number>();
              const movesWithSeason = plannedMoves.map((move) => {
                const number = extractArchiveSeason(move.target) ?? extractArchiveSeason(move.source);
                const s = number === undefined ? undefined : String(number).padStart(2, "0");
                if (s) seasonCounts.set(s, (seasonCounts.get(s) ?? 0) + 1);
                return { move, season: s };
              });
              const groups = new Map<string | undefined, typeof movesWithSeason>();
              for (const entry of movesWithSeason) {
                const existing = groups.get(entry.season);
                if (existing) existing.push(entry);
                else groups.set(entry.season, [entry]);
              }
              const sortedMoves = [...groups.values()].flat();
              return sortedMoves.flatMap(({ move, season }, index) => {
              const rows: ReactNode[] = [];
              const collapsed = Boolean(season && collapsedSeasons.includes(season));
              if (season && sortedMoves[index - 1]?.season !== season) {
                rows.push(
                  <tr key={`season-header-${season}`} className="naming-season-divider">
                    <td colSpan={archiveBatchId ? 4 : 3}>
                      <button type="button" aria-expanded={!collapsed} disabled={Boolean(activeEdit && groups.get(season)?.some(({ move }) => move.source === activeEdit.source))} onClick={() => setCollapsedSeasons((current) =>
                        collapsed ? current.filter((value) => value !== season) : [...current, season])}>
                        {collapsed ? <ChevronRight size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
                        Sezon {season} <span className="naming-count-pill">{seasonCounts.get(season)} dosya</span>
                      </button>
                    </td>
                  </tr>,
                );
              }
              if (collapsed) return rows;
              const isEditingThis = activeEdit?.source === move.source;
              const displayedTarget = isEditingThis && activeEdit
                ? (() => {
                    const slash = Math.max(move.target.lastIndexOf("/"), move.target.lastIndexOf("\\"));
                    const prefix = slash >= 0 ? move.target.slice(0, slash + 1) : "";
                    return `${prefix}${activeEdit.target}`;
                  })()
                : move.target;
              const isSelected = (!archive || unified) && activeMove?.source === move.source;
              const infoRow = visibleAnalysis?.find((r) => r.source === move.source);
              const infoSummary = infoRow
                ? [infoRow.filename.title, infoRow.filename.season && infoRow.filename.number
                    ? `S${infoRow.filename.season}E${infoRow.filename.number}` : infoRow.filename.year,
                    infoRow.filename.episode_title].filter(Boolean).join(" · ")
                : "";
              const parsedBit = infoRow?.filename.bit;
              const extraBit = parsedBit && !infoRow?.video?.split(" · ").includes(parsedBit) ? parsedBit : undefined;
              const techSummary = infoRow
                ? ([infoRow.dimensions || infoRow.filename.resolution, infoRow.video || infoRow.filename.codec,
                    extraBit, infoRow.audio || infoRow.filename.channels].filter(Boolean).join(" · ") || infoRow.probeStatus)
                : "";
              const production = archive && autoProduction && productionEvidence(move.source) ? productionDecisions[move.source] ?? { status: "unknown", detail: "Yapım türü doğrulanmadı." } as ProductionDecision : undefined;
              rows.push(<tr
              key={move.source}
              className={`naming-card-row${isSelected ? " naming-row-selected" : ""}${archiveBatchId ? " has-check" : ""}${infoRow || production ? " has-meta" : ""}`}
              onClick={() => (!archive || unified) && setSelectedSource(move.source)}
            >
              {archiveBatchId && <td className="naming-cell-check"><input type="checkbox" aria-label={`Seç: ${move.source}`}
                checked={checked.includes(move.source)} disabled={pending} onChange={(event) =>
                  setCheckedRows({ id: archiveBatchId, sources: event.target.checked
                    ? [...checked, move.source] : checked.filter((source) => source !== move.source) })} /></td>}
              <td className="naming-cell-source" title={move.source}>{(!archive || unified) ? <button type="button" className="naming-row-source"
                aria-pressed={isSelected} onClick={() => setSelectedSource(move.source)}>
                {move.source}
              </button> : move.source}</td>
              <td className="naming-cell-target naming-target-cell" title={displayedTarget}>{displayedTarget}</td>
              {(infoRow || production) && (
                <td className="naming-cell-meta">
                  {production && <>
                    <span className={`naming-meta-pill production-${production.status}`} title={production.detail}>
                      {production.kind ? `${choiceForDecision(production)} · ` : ""}{({ matched: "Sağlayıcı eşleşmesi", suggested: "Öneri", ambiguous: "Çelişkili", unknown: "Belirsiz", manual: "Elle doğrulandı" })[production.status]}
                    </span>
                    <select aria-label={`Yapım türü seç: ${move.source}`} className="production-choice" value={choiceForDecision(production)} disabled={pending}
                      onClick={event => event.stopPropagation()} onChange={event => {
                        if (event.target.value) void chooseProduction(move.source, event.target.value as ProductionChoice);
                      }}>
                      <option value="">Türü seç…</option>
                      {productionChoices.map(choice => <option key={choice} value={choice}>{choice}</option>)}
                    </select>
                    {Boolean(production.candidates?.length) && <button type="button" className="production-confirm" disabled={pending} onClick={event => {
                      event.stopPropagation(); setSelectedSource(move.source); setYearCandidates(production.candidates ?? []); setMatchedShow(undefined);
                    }}>Adayları göster ({production.candidates?.length})</button>}
                    {production.status === "suggested" && production.kind && <button type="button" className="production-confirm" disabled={pending} onClick={event => {
                      event.stopPropagation(); const choice = choiceForDecision(production); if (choice) void chooseProduction(move.source, choice);
                    }}>Türü doğrula</button>}
                  </>}

                  {infoSummary && <span className="naming-meta-pill">{infoSummary}</span>}
                  {techSummary && <span className="naming-meta-pill is-tech" title={infoRow?.probeStatus}>{techSummary}</span>}
                </td>
              )}
              <td className="naming-cell-actions">
                {(!archive || unified) && namingPlanId && (
                  <button
                    type="button"
                    className="naming-icon-btn"
                    disabled={pending}
                    title="Hedef adını düzenle"
                    aria-label={`Hedef adını düzenle: ${move.source}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedSource(move.source);
                      setEdit({
                        id: namingPlanId,
                        source: move.source,
                        target: move.target.split(/[\\/]/).pop() ?? move.target,
                      });
                    }}
                  >
                    <Pencil size={13} aria-hidden="true" />
                  </button>
                )}
                {onOpenInMkv && move.source.toLowerCase().endsWith(".mkv") && (
                  <button
                    type="button"
                    className="naming-mkv-chip"
                    title="MKV Merkezi'nde aç"
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpenInMkv(move.source);
                    }}
                  >
                    MKV
                  </button>
                )}
              </td>
            </tr>);
              return rows;
            });
            })()}
            {plannedMoves.length === 0 && !active && <tr className="naming-empty-row"><td colSpan={3}>Adlandırma planı boş.</td></tr>}
            </tbody>
          </table>
          </div>
          {activeEdit && <form className="action-row naming-target-editor" onSubmit={saveTarget}>
            <label>Yeni dosya adı
              <input value={activeEdit.target} required maxLength={240} disabled={pending}
                onChange={(event) => setEdit({ ...activeEdit, target: event.target.value })} />
            </label>
            <button className="release-primary" type="submit" disabled={pending}>Hedefi doğrula</button>
            <button type="button" disabled={pending} onClick={() => setEdit(undefined)}>Vazgeç</button>
          </form>}
          <NamingLookupCards
            visibleOnline={visibleOnline}
            visibleTmdb={visibleTmdb}
            pending={pending}
            onCloseOnline={() => setOnline(undefined)}
            onCloseTmdb={() => setTmdb(undefined)}
            onSelectOnlineCandidate={(source, showId) => void lookupOnline(source, showId)}
            onSelectTmdbCandidate={(source, row) => proposeTmdbTitle(source, row)}
          />
          {blockingMissingLabels.length > 0 && (
            <FeedbackNotice role="alert" className="archive-preview-warning" persistent>
              Eksik bileşenler var ({blockingMissingLabels.join(", ")}). İşlem yapabilmek için sağ panelden elle doldurup “Seçili profili güncelle”ye basın veya ilgili bileşenin işaretini kaldırın.
            </FeedbackNotice>
          )}
          <div className="wire-confirm-footer">
            <div className="wire-footer-checks">
              {(!archive || unified) && (
                <>
                  <label>
                    <input
                      type="checkbox"
                      disabled={pending}
                      checked={typeof effectiveProfile === "string"
                        ? effectiveProfile === "movie"
                        : effectiveProfile.folder === "Klasörleme yok"}
                      onChange={(e) => {
                        const nextFolder: CustomNamingProfile["folder"] = e.target.checked
                          ? "Klasörleme yok"
                          : "Kompakt Düzen";
                        const updated: CustomNamingProfile = { ...customDraft, folder: nextFolder };
                        setCustomDraft(updated);
                        setCustomProfile(updated);
                        try { storeProfile(updated); } catch { /* ignore */ }
                        void liveReplan(updated);
                      }}
                    />
                    {" "}Klasörsüz (yerinde)
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      disabled={pending}
                      checked={syncInternalTitle}
                      onChange={(e) => setSyncInternalTitle(e.target.checked)}
                    />
                    {" "}MKV iç başlığı eşitle
                  </label>
                </>
              )}
            </div>
            <div className="wire-footer-actions">
              {archiveBatchId && (
                <>
                  <button
                    type="button"
                    aria-label="Tümünü seç / kaldır"
                    disabled={pending || plannedMoves.length === 0}
                    onClick={() =>
                      setCheckedRows({
                        id: archiveBatchId,
                        sources: checked.length === plannedMoves.length
                          ? []
                          : plannedMoves.map(({ source }) => source),
                      })}
                  >
                    <CheckSquare size={13} aria-hidden="true" /> {checked.length === plannedMoves.length && plannedMoves.length > 0 ? "Seçimi kaldır" : "Tümünü seç"}
                  </button>
                  {checked.length > 0 && (
                    <button
                      type="button"
                      aria-label="İşaretlileri listeden çıkar"
                      disabled={pending}
                      onClick={() => void removeCheckedRows()}
                    >
                      <Trash2 size={13} aria-hidden="true" /> Çıkar ({checked.length})
                    </button>
                  )}
                </>
              )}
              <button type="button" disabled={pending || plannedMoves.length === 0}
                title="Hedef düzenlemelerini ve inceleme sonuçlarını sıfırla (dosyalar listede kalır)"
                onClick={() => {
                  setEdit(undefined);
                  setOnline(undefined);
                  setTmdb(undefined);
                  setAnalysis(undefined);
                  setPreview("Hedef düzenlemeleri ve inceleme sonuçları sıfırlandı; seçili dosyalar listede korundu.");
                }}><RotateCcw size={13} aria-hidden="true" /> Planı temizle</button>
              <button type="button" aria-label="Listeyi temizle" title="Tüm dosyaları listeden kaldır" disabled={pending || plannedMoves.length === 0}
                onClick={() => {
                  setPlan(undefined);
                  setBatchPlan(undefined);
                  setCollectionMapped([]);
                  setEdit(undefined);
                  setOnline(undefined);
                  setTmdb(undefined);
                  setAnalysis(undefined);
                  setPreview("");
                  clearLookupInfo();
                }}><Trash2 size={13} aria-hidden="true" /> Temizle</button>
              {unresolvedProduction > 0 && <label className="production-approval" title="Doğrulanmamış türler kesin bilgi değildir. Yalnızca gösterilen taslak hedefleri kabul eder.">
                <input type="checkbox" checked={confirmedDrafts} disabled={pending} onChange={event => setConfirmedDrafts(event.target.checked)} />
                {unresolvedProduction} belirsiz dosyanın taslak hedeflerini kontrol ettim
              </label>}
              <button className="release-primary" type="button"
                aria-label={archive ? "Onayla ve uygula" : batchPlan ? "Toplu taşımayı uygula" : "Taşımayı uygula"}
                disabled={pending || Boolean(activeEdit) || plannedMoves.length === 0 || blockingMissingLabels.length > 0 || productionApprovalRequired}
                onClick={() => void (batchPlan ? applyBatch() : apply())}>
                <Check size={14} aria-hidden="true" /> {archive
                  ? (plannedMoves.length > 0 ? `Onayla ve Uygula (${plannedMoves.length})` : "Onayla ve Uygula")
                  : batchPlan ? "Toplu taşımayı uygula" : "Taşımayı uygula"}
              </button>
            </div>
          </div>
        </section>}
        {archive && <section className="release-data-panel" hidden={archiveView !== "tree"} aria-label="Canlı klasör ağacı">
          <div className="naming-panel-head">
            <h2>Klasör Ağacı <span className="naming-count-pill">{targetFolders.size}</span></h2>
            <nav className="mkv-filter-seg" aria-label="Arşiv görünümü">
              <button type="button" onClick={() => setArchiveView("files")}>
                <ListVideo size={13} aria-hidden="true" /> Liste
              </button>
              <button type="button" className="is-active" aria-pressed="true" onClick={() => setArchiveView("tree")}>
                <FolderTree size={13} aria-hidden="true" /> Klasör Ağacı ({targetFolders.size})
              </button>
            </nav>
          </div>
          {targetFolders.size === 0 ? <FeedbackNotice tone="info">Klasör ağacını görmek için dosya ekleyin.</FeedbackNotice> :
            <div className="naming-folder-tree">
              {Array.from(targetFolders, ([folder, seasons]) => (
                <section key={folder}>
                  <h3>{folder || "Hedef kök klasör"}</h3>
                  {Array.from(seasons, ([season, files]) => (
                    <details className="naming-tree-season" key={season ?? "other"}>
                      <summary>
                        {season === undefined ? "Dosyalar" : `Sezon ${String(season).padStart(2, "0")}`}
                        <span className="naming-count-pill">{files.length} dosya</span>
                      </summary>
                      <ul>{files.map(({ name, source }) => <li key={source}>{name}</li>)}</ul>
                    </details>
                  ))}
                </section>
              ))}
            </div>}
        </section>}
      </div>}
        <FeedbackNotice as="div"
          role="status"
          tone={pending ? "progress" : previewTone}
        >
          <span>{pending && preview.endsWith("…")
            ? preview
            : action === "lookup" ? "Çevrimiçi bilgiler aranıyor…" : action === "revise" ? "Hedef adı doğrulanıyor…" : action === "inspect" ? "Bölüm ve teknik bilgiler okunuyor…" : action === "batchApply" ? "Dosyalar hedef klasörlere taşınıyor…" :
              action === "history" ? "Taşıma geçmişi okunuyor…" : action === "undo" ? "Dosya geri taşınıyor…" :
              action === "apply" ? "Dosya taşınıyor…" : action === "batchPrepare" ? "Dosyalar taranıyor ve plan hazırlanıyor…" :
              pending ? "Taşıma planı güncelleniyor…" : preview}</span>
          {!plan && !batchPlan && filePicker && hasOutputFolder && (
            <button type="button" className="naming-result-folder"
              disabled={pending} onClick={() => void openNamingResultFolder().catch(() => { /* ignore */ })}>
              <FolderOpen size={13} aria-hidden="true" /> Klasörü aç
            </button>
          )}
        </FeedbackNotice>
      {!plan && !batchPlan && lastMove && (
        <div className="rename-plan action-row">
          <p className="naming-last-move">Son taşıma · {lastMove.target}</p>
          <button type="button" disabled={pending} onClick={() => void undo(lastMove.id, lastMove.transfer)}>
            <RotateCcw size={14} aria-hidden="true" /> Son taşımayı geri al
          </button>
        </div>
      )}
      {(!filePicker || historyError || history !== undefined) && (
        <div className="rename-history">
          {!filePicker && <button type="button" disabled={pending} onClick={showHistory}>Taşıma geçmişini göster</button>}
          {filePicker && (
            <div className="naming-lookup-head">
              <strong>Taşıma Geçmişi</strong>
              <button type="button" onClick={() => { setHistory(undefined); setHistoryError(""); }}>Geçmişi kapat</button>
            </div>
          )}
          {historyError && <FeedbackNotice role="alert">{historyError}</FeedbackNotice>}
          {history?.length === 0 && <p>Kayıtlı taşıma yok.</p>}
          {history && history.length > 0 && (
            <ul aria-label="Taşıma geçmişi">
              {history.map((entry) => (
                <li key={(entry.transfer ? "transfer-" : "rename-") + entry.id}>
                  <p>{entry.source && entry.target ? entry.source + " → " + entry.target : "İşlem kaydı okunamadı."}</p>
                  {entry.transfer && <p>İkinci klasöre taşıma</p>}
                  <p>{entry.status === "undone" ? "Geri alındı" : entry.status === "review" ? "İnceleme gerekli" : "Tamamlandı"}</p>
                  {entry.canUndo && <button type="button" disabled={pending}
                    onClick={() => void undo(entry.id, entry.transfer)}>Bu taşımayı geri al</button>}
                  {entry.transfer && entry.canResume && <button type="button" disabled={pending}
                    onClick={() => void resume(entry.id, entry.resumeUndo === true)}>
                    {entry.resumeUndo ? "Yarım kalan geri almayı tamamla" : "Yarım kalan taşımayı tamamla"}
                  </button>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
