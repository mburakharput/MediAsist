import { invoke } from "@tauri-apps/api/core";
import { parseAppInfo, parseArchiveSummary, parseProviderSummary } from "../types/contracts";

export async function getAppInfo() {
  return parseAppInfo(await invoke<unknown>("get_app_info"));
}

export async function scanDevelopmentArchive() {
  return parseArchiveSummary(await invoke<unknown>("scan_development_archive"));
}

export async function scanReleaseArchive() {
  return parseArchiveSummary(await invoke<unknown>("scan_release_archive"));
}

type ArchiveImportResult = { folder: string; files: number; summary: unknown };

function parseArchiveImport(result: ArchiveImportResult) {
  return { ...result, summary: result.summary === null ? undefined : parseArchiveSummary(result.summary) };
}

export async function importReleaseMediaArchive() {
  return parseArchiveImport(await invoke<ArchiveImportResult>("import_release_media_archive"));
}

export async function importReleaseMediaZip() {
  return parseArchiveImport(await invoke<ArchiveImportResult>("import_release_media_zip"));
}

export function selectReleaseRarTools() {
  return invoke<void>("select_release_rar_tools");
}

export async function importReleaseMediaRar() {
  return parseArchiveImport(await invoke<ArchiveImportResult>("import_release_media_rar"));
}

export async function openDroppedArchive(id: number) {
  const result = await invoke<{ kind: "folder"; summary: unknown } | { kind: "zip" | "rar"; imported: ArchiveImportResult }>(
    "open_dropped_archive", { id },
  );
  if (result.kind === "folder") return { kind: "folder" as const, summary: parseArchiveSummary(result.summary) };
  return { kind: result.kind, ...parseArchiveImport(result.imported) };
}

export function discardDroppedArchive(id: number) {
  return invoke<void>("discard_dropped_archive", { id });
}

export interface IntegrityReport {
  counts: Record<string, number>;
  total: number;
  issues: number;
  rows: { path: string; status: string; bytes: string; sha256: string; group?: number }[];
}

export function setArchiveIntegritySource(dropId?: number, clear?: boolean) {
  return invoke<string | null>("set_archive_integrity_source", {
    ...(dropId !== undefined ? { dropId } : {}),
    ...(clear ? { clear: true } : {}),
  });
}

export function createArchiveIntegrity(dropId?: number) {
  return invoke<{ name: string; files: number }>(
    "create_archive_integrity",
    dropId !== undefined ? { dropId } : undefined,
  );
}

export function compareArchiveIntegrity() {
  return invoke<IntegrityReport>("compare_archive_integrity");
}

export interface MissingSeasonRow {
  season: number;
  totalEpisodes: number;
  presentCount: number;
  missingEpisodes: string[];
  presentFiles?: string[];
}

export interface MissingEpisodesReport {
  showTitle: string;
  provider: string;
  totalPresent: number;
  totalMissing: number;
  seasons: MissingSeasonRow[];
}

export function scanMissingEpisodes() {
  return invoke<MissingEpisodesReport>("scan_missing_episodes");
}

export function findArchiveDuplicates() {
  return invoke<IntegrityReport>("find_archive_duplicates");
}

export function cancelArchiveIntegrity() {
  return invoke<boolean>("cancel_archive_integrity");
}

export async function lookupDevelopmentArchive(title: string, year: string, series: boolean) {
  return parseProviderSummary(await invoke<unknown>("lookup_development_archive", { title, year, series }));
}

export function selectDevelopmentShow(title: string, year: string, showId: number) {
  return invoke<void>("select_development_show", { title, year, showId });
}

export interface CustomNamingProfile {
  kind: "Dizi" | "Mini Dizi" | "Belgesel" | "Animasyon" | "Film";
  separator: "." | " " | "_" | "-" | " - " | "∕" | "∖";
  groupSeparator?: "-" | "." | "Bileşen ayırıcısı";
  fields?: string[];
  folder: "Kompakt Düzen" | "Sezon Klasörü" | "Klasörleme yok" | "Film Klasörü"
    | "Film Klasörü (Yılsız)" | "Film Klasörü + Çözünürlük"
    | "Mini dizi / tek sezon / belgesel" | "Mini dizi (Yılsız)"
    | "Dizi Adı S01" | "S01 - Yapım Adı" | "Yapım Adı - 1. Sezon"
    | "Türkçe Klasörleme" | "Türkçe Sıralı" | "Standart Sezon Düzeni" | "Özel Arşiv Formatım" | "Özel şablon";
  includeSeriesFolder?: boolean;
  includeSeasonFolder?: boolean;
  includeRootYear?: boolean;
  includeRootResolution?: boolean;
  includeSeasonYear?: boolean;
  seriesFirstYear?: string;
  seriesLastYear?: string;
  seasonFirstYear?: string;
  seasonLastYear?: string;
  seasonYearMap?: Record<string, [string, string]>;
  rootTemplate?: string;
  seasonTemplate?: string;
  fallbackFields?: Record<string, string>;
  yearParentheses: boolean;
  countryFolders?: Record<string, string>;
  episodeTitles?: Record<string, string>;
  titleStyle?: import("../productionTitleStyle").ProductionTitleStyle;
  titleOverride?: string;
}

export type DevelopmentNamingProfile = "seriesCompact" | "movie" | CustomNamingProfile;

export interface ReleaseProviderResult {
  tvmazeStatus: string;
  matchedTitle: string;
  imdbStatus: string;
  imdbRating: string;
  episodes: number;
  candidates: Array<{ id: number; name: string; premiered?: string }>;
  missingCount: number | null;
  missing: string[];
  missingLinks?: { code: string; title: string; url: string }[];
}

export function lookupReleaseArchive(
  key: string,
  title: string,
  year: string,
  series: boolean,
  forceRefresh = false,
) {
  return invoke<ReleaseProviderResult>("lookup_release_archive", {
    key,
    title,
    year,
    series,
    forceRefresh,
  });
}

export function selectReleaseShow(key: string, showId: number) {
  return invoke<void>("select_release_show", { key, showId });
}

export function prepareSelectedTransfer(profile: DevelopmentNamingProfile) {
  return readMove("prepare_selected_transfer", { profile });
}

export async function previewDevelopmentName(filename: string, profile: DevelopmentNamingProfile) {
  const result = await invoke<unknown>("preview_development_name", { filename, profile });
  if (typeof result !== "object" || result === null ||
      !("schemaVersion" in result) || result.schemaVersion !== 1 ||
      !("target" in result) || typeof result.target !== "string" || !result.target) {
    throw new Error("Adlandırma önizlemesi okunamadı.");
  }
  return result.target;
}

export async function prepareDevelopmentRename(filename: string, profile: DevelopmentNamingProfile) {
  return prepareMove("prepare_development_rename", filename, profile);
}

export function prepareSelectedRename(profile: DevelopmentNamingProfile, automaticKind?: boolean) {
  return readMove("prepare_selected_rename", { profile, ...(automaticKind ? { automaticKind } : {}) });
}

export async function prepareDevelopmentTransfer(filename: string, profile: DevelopmentNamingProfile) {
  return prepareMove("prepare_development_transfer", filename, profile);
}

async function prepareMove(command: string, filename: string, profile: DevelopmentNamingProfile) {
  return readMove(command, { filename, profile });
}

async function readMove(command: string, args: { filename?: string; profile: DevelopmentNamingProfile }) {
  return parseMove(await invoke<unknown>(command, args));
}

function parseMove(result: unknown) {
  if (typeof result !== "object" || result === null ||
      !("schemaVersion" in result) || result.schemaVersion !== 1 ||
      !("id" in result) || typeof result.id !== "string" || !result.id ||
      !("source" in result) || typeof result.source !== "string" ||
      !("target" in result) || typeof result.target !== "string") {
    throw new Error("Taşıma planı okunamadı.");
  }
  return { id: result.id, source: result.source, target: result.target };
}

export async function applyDevelopmentTransfer(id: string) {
  const result = await invoke<unknown>("apply_development_transfer", { id });
  if (typeof result !== "string" || !result) throw new Error("Taşıma sonucu okunamadı.");
  return { id, target: result };
}

export async function undoDevelopmentTransfer(id: string) {
  const result = await invoke<unknown>("undo_development_transfer", { id });
  if (typeof result !== "string" || !result) throw new Error("Geri alma sonucu okunamadı.");
  return result;
}

export async function resumeDevelopmentTransfer(id: string) {
  const result = await invoke<unknown>("resume_development_transfer", { id });
  if (typeof result !== "string" || !result) throw new Error("Taşıma sonucu okunamadı.");
  return result;
}

export async function prepareDevelopmentBatch(filenames: string[], profile: DevelopmentNamingProfile) {
  const result = await invoke<unknown>("prepare_development_batch", { filenames, profile });
  return parseBatchPlan(result, filenames.length);
}

export async function prepareSelectedBatch(profile: DevelopmentNamingProfile, appendTo?: string, automaticKind?: boolean) {
  return parseBatchPlan(await invoke<unknown>("prepare_selected_batch", { profile, ...(appendTo ? { appendTo } : {}), ...(automaticKind ? { automaticKind } : {}) }), undefined, 1);
}

export async function prepareSelectedFolder(profile: DevelopmentNamingProfile, automaticKind?: boolean) {
  return parseBatchPlan(await invoke<unknown>("prepare_selected_folder", { profile, ...(automaticKind ? { automaticKind } : {}) }), undefined, 1);
}

export async function replanNamingProfile(id: string, profile: DevelopmentNamingProfile, sourceProfiles?: Record<string, CustomNamingProfile>) {
  return parseBatchPlan(await invoke<unknown>("replan_naming_profile", { id, profile, ...(sourceProfiles ? { sourceProfiles } : {}) }), undefined, 1);
}

export async function reviseNamingTargetsBatch(
  id: string,
  revisions: { source: string; target: string }[],
  archiveSeason = false,
) {
  return parseBatchPlan(await invoke<unknown>("revise_naming_targets_batch", { id, revisions, ...(archiveSeason ? { archiveSeason } : {}) }), undefined, 1);
}

export interface StoredNamingPreset {
  name: string;
  profile: CustomNamingProfile;
}

export async function loadNamingPresets(): Promise<StoredNamingPreset[]> {
  const raw = await invoke<unknown>("load_naming_presets");
  return Array.isArray(raw)
    ? raw.filter((p): p is StoredNamingPreset =>
        Boolean(p && typeof p === "object" && "name" in p && typeof p.name === "string" && "profile" in p && typeof p.profile === "object"))
    : [];
}

export async function saveNamingPresets(presets: StoredNamingPreset[]): Promise<void> {
  await invoke("save_naming_presets", { presets });
}

export async function prepareDroppedRename(id: number, profile: DevelopmentNamingProfile, appendTo?: string, automaticKind?: boolean) {
  const result = await invoke<{ kind: "single" | "batch"; plan: unknown }>("prepare_dropped_rename", { id, profile, ...(appendTo ? { appendTo } : {}), ...(automaticKind ? { automaticKind } : {}) });
  return result.kind === "single"
    ? { kind: "single" as const, plan: parseMove(result.plan) }
    : { kind: "batch" as const, plan: parseBatchPlan(result.plan) };
}

function parseBatchPlan(result: unknown, expectedLength?: number, minimumLength = 2) {
  if (typeof result !== "object" || result === null ||
      !("schemaVersion" in result) || result.schemaVersion !== 1 ||
      !("id" in result) || typeof result.id !== "string" || !result.id ||
      !("moves" in result) || !Array.isArray(result.moves) ||
      result.moves.length < minimumLength || result.moves.length > 500 ||
      (expectedLength !== undefined && result.moves.length !== expectedLength) ||
      !result.moves.every((move) => typeof move === "object" && move !== null &&
        typeof move.source === "string" && typeof move.target === "string")) {
    throw new Error("Toplu taşıma planı okunamadı.");
  }
  return { id: result.id, moves: result.moves as { source: string; target: string }[] };
}

export interface NamingMediaInfo {
  source: string;
  filename: Record<string, string>;
  episodeFromProvider?: boolean;
  episodeLanguage?: string;
  providerShow?: { id: number; title: string; premiered: string };
  video: string | null;
  dimensions: string | null;
  audio: string | null;
  internalTitle?: string;
  probeStatus: string;
}

export interface MatchedShowInspectInput {
  provider: string;
  id: number;
  source: string;
  episodeLanguage?: "original" | "tr-TR" | "en-US";
}

export function inspectNamingPlan(
  id: string,
  series: boolean,
  matched?: { provider: string; id: number; source: string },
  selectedSources?: string[],
  episodeLanguage?: "original" | "tr-TR" | "en-US",
  matchedShows?: MatchedShowInspectInput[],
) {
  return invoke<NamingMediaInfo[]>("inspect_naming_plan", {
    id,
    series,
    ...(selectedSources ? { selectedSources } : {}),
    ...(episodeLanguage ? { episodeLanguage } : {}),
    ...(matched ? { matchedProvider: matched.provider, matchedId: matched.id, matchedSource: matched.source } : {}),
    ...(matchedShows && matchedShows.length > 0 ? { matchedShows } : {}),
  });
}

export interface NamingOnlineInfo {
  matchedTitle: string;
  episodeName: string | null;
  tvmazeStatus: string;
  imdbStatus: string;
  imdbRating: string;
  candidates?: { id: number; name: string; premiered: string }[];
}

export function lookupNamingEpisode(id: string, source: string, series: boolean, showId?: number) {
  return invoke<NamingOnlineInfo>("lookup_naming_episode", { id, source, series, ...(showId === undefined ? {} : { showId }) });
}

export interface YearLookupCandidateDto {
  source: string;
  id: number;
  title: string;
  year: string;
  detail: string;
  posterUrl?: string;
}

export function fetchCandidatePosterPreview(posterUrl: string) {
  return invoke<string>("fetch_candidate_poster_preview", { posterUrl });
}

export interface ArchiveSeriesYearsDto {
  provider?: string | null;
  providerId?: number | null;
  imdbId?: string | null;
  classificationEvidence?: string;
  identityMatched?: boolean;
  productionKind?: "Dizi" | "Mini Dizi" | "Belgesel" | "Animasyon" | "Film" | null;
  matchedTitle: string;
  originalTitle?: string;
  turkishTitle?: string;
  productionCountries?: string[];
  seriesFirstYear: string;
  seriesLastYear: string;
  seasonYears: Record<string, [string, string]>;
  candidates?: YearLookupCandidateDto[];
  posterUrl?: string;
  detail?: string;
  overview?: string;
}

export type ProductionPage = { site: "imdb" | "tmdbMovie" | "tmdbTv"; id: string };

export function openProductionPage(page: ProductionPage) {
  return invoke<void>("open_production_page", page);
}

export function lookupArchiveSeriesYears(
  id: string,
  options?: { selectedSource?: string; selectedId?: number; imdbId?: string; automatic?: boolean; movie?: boolean; sourceFile?: string },
) {
  return invoke<ArchiveSeriesYearsDto>("lookup_archive_series_years", {
    id,
    ...(options?.automatic ? { automatic: true } : {}),
    ...(options?.movie ? { movie: true } : {}),
    ...(options?.sourceFile ? { sourceFile: options.sourceFile } : {}),
    ...(options?.selectedSource ? { selectedSource: options.selectedSource } : {}),
    ...(options?.selectedId !== undefined ? { selectedId: options.selectedId } : {}),
    ...(options?.imdbId ? { imdbId: options.imdbId } : {}),
  });
}

export interface TmdbNamingMatch {
  id: number;
  title: string;
  originalTitle: string;
  year: string;
}

export function searchNamingTmdb(id: string, source: string, series: boolean) {
  return invoke<TmdbNamingMatch[]>("search_naming_tmdb", { id, source, series });
}

export async function addNamingSidecars(id: string) {
  return parseBatchPlan(await invoke<unknown>("add_naming_sidecars", { id }));
}

export async function retainNamingPlanSources(id: string, sources: string[]) {
  return parseBatchPlan(await invoke<unknown>("retain_naming_plan_sources", { id, sources }), sources.length, 1);
}

export async function reviseNamingTarget(id: string, source: string, target: string) {
  const result = await invoke<unknown>("revise_naming_target", { id, source, target });
  return parseBatchPlan(result, undefined, 1);
}

export async function applyDevelopmentBatch(id: string, syncInternalTitle?: boolean, sources?: string[]) {
  const payload = { id, ...(syncInternalTitle ? { syncInternalTitle: true } : {}), ...(sources ? { sources } : {}) };
  const result = await invoke<unknown>("apply_development_batch", payload);
  const count = typeof result === "number" ? result :
    result && typeof result === "object" && "count" in result ? result.count : undefined;
  if (typeof count !== "number" || !Number.isSafeInteger(count) || count < 1) {
    throw new Error("Toplu taşıma sonucu okunamadı.");
  }
  const warnings = result && typeof result === "object" && "warnings" in result && Array.isArray(result.warnings)
    ? result.warnings.filter((value): value is string => typeof value === "string") : [];
  const remaining = result && typeof result === "object" && "remaining" in result && result.remaining
    ? parseBatchPlan(result.remaining, undefined, 1) : undefined;
  return { count, warnings, remaining };
}

export async function applyDevelopmentRename(id: string, syncInternalTitle?: boolean) {
  const payload = syncInternalTitle ? { id, syncInternalTitle: true } : { id };
  const result = await invoke<unknown>("apply_development_rename", payload);
  if (typeof result !== "object" || result === null ||
      !("schemaVersion" in result) || result.schemaVersion !== 1 ||
      !("id" in result) || result.id !== id ||
      !("target" in result) || typeof result.target !== "string" || !result.target) {
    throw new Error("Taşıma sonucu okunamadı.");
  }
  const warnings = "warnings" in result && Array.isArray(result.warnings)
    ? result.warnings.filter((value): value is string => typeof value === "string") : [];
  return { id, target: result.target, warnings };
}

export function applyNamingFolderPosters(
  items: Array<{ folder: string; pngBytes: number[]; title: string }>,
) {
  return invoke<number>("apply_naming_folder_posters", { items });
}

export function openNamingResultFolder() {
  return invoke<void>("open_naming_result_folder");
}

export async function undoDevelopmentRename(id: string) {
  const result = await invoke<unknown>("undo_development_rename", { id });
  if (typeof result !== "string" || !result) throw new Error("Geri alma sonucu okunamadı.");
  return result;
}

export interface DevelopmentRenameHistoryEntry {
  id: string;
  source: string;
  target: string;
  status: "committed" | "undone" | "review";
  canUndo: boolean;
  canResume?: boolean;
  resumeUndo?: boolean;
}

export async function listDevelopmentRenameHistory(transfer = false) {
  const command = transfer ? "list_development_transfer_history" : "list_development_rename_history";
  const result = await invoke<unknown>(command);
  if (!Array.isArray(result) || result.length > 20 ||
      !result.every((entry) =>
        typeof entry === "object" && entry !== null &&
        typeof entry.id === "string" && typeof entry.source === "string" &&
        typeof entry.target === "string" && typeof entry.canUndo === "boolean" &&
        (entry.canResume === undefined || typeof entry.canResume === "boolean") &&
        (entry.resumeUndo === undefined || typeof entry.resumeUndo === "boolean") &&
        ["committed", "undone", "review"].includes(entry.status))) {
    throw new Error("Taşıma geçmişi okunamadı.");
  }
  return result as DevelopmentRenameHistoryEntry[];
}

export async function normalizeTitle(title: string) {
  const result = await invoke<unknown>("normalize_title", { title });
  if (typeof result !== "string") throw new Error("Geçersiz başlık yanıtı.");
  return result;
}

export interface MediaTrack {
  id: number;
  kind: string;
  codec?: string;
  language?: string;
  name?: string;
  isDefault: boolean;
  channels?: number;
}

export interface MediaReport {
  tracks: MediaTrack[];
  raw: unknown;
}

export interface SubtitlePlan {
  kept: MediaTrack[];
  removed: MediaTrack[];
  unclear: MediaTrack[];
  defaultId?: number;
}

export interface RemuxPlan {
  keptSubtitles: MediaTrack[];
  defaultSubtitleId?: number;
  audioKept?: number[];
  audioNames?: Record<number, string>;
  embedSubtitle?: { relativePath: string; sha256: string };
  normalizeAudioNames?: boolean;
  keepBackup?: boolean;
}

export interface RemuxResult {
  target: string;
  backup?: string;
  verifiedSubtitles: number;
  verifiedAudio: number;
}

export interface TitleSyncResult {
  target: string;
  title: string;
  backup: string;
}

export interface ExportResult {
  outputPath: string;
  bytes: number;
}

export interface SingleToolStatus {
  name: string;
  path?: string;
  origin?: string;
  present: boolean;
}

export interface ComponentGroupReport {
  group: string;
  status: string;
  tools: SingleToolStatus[];
}

export interface NativePlayerEngineDto {
  engine: string;
  available: boolean;
  path?: string | null;
  detail: string;
}

export interface NativeVideoStatusDto {
  active: boolean;
  playing: boolean;
  currentMs: number;
  durationMs: number;
  audioTracks?: { id: number; name: string }[];
  audioTrackId?: number | null;
  error?: string | null;
}

export interface MediaComponentsSummary {
  schemaVersion: number;
  groups: ComponentGroupReport[];
  allCompatible: boolean;
  nativePlayer?: NativePlayerEngineDto;
}

export async function inspectDevelopmentMedia(relative: string, tool?: string) {
  return invoke<MediaReport>("inspect_development_media", { relative, tool });
}

export async function planDevelopmentTracks(relative: string) {
  return invoke<SubtitlePlan>("plan_development_tracks", { relative });
}

export async function applyDevelopmentRemux(relative: string, plan: RemuxPlan) {
  return invoke<RemuxResult>("apply_development_remux", { relative, plan });
}

export async function syncDevelopmentInternalTitle(relative: string) {
  return invoke<TitleSyncResult>("sync_development_internal_title", { relative });
}

export async function exportDevelopmentTrack(relative: string, trackId: number, formatName: string, target: string) {
  return invoke<ExportResult>("export_development_track", { relative, trackId, formatName, target });
}

export async function clipDevelopmentVideo(relative: string, startMs: number, endMs: number, formatName: string, target: string) {
  return invoke<ExportResult>("clip_development_video", { relative, startMs, endMs, formatName, target });
}

export async function getDevelopmentMediaComponents() {
  return invoke<MediaComponentsSummary>("get_development_media_components");
}

export interface MergeSelection {
  relative: string;
  trackId: number;
}

export interface ComponentInstallResult {
  component: string;
  status: string;
  version: string;
  directory: string;
}

export async function mergeDevelopmentTracks(selections: MergeSelection[], target: string) {
  return invoke<ExportResult>("merge_development_tracks", { selections, target });
}

export async function stageDevelopmentComponent(group: string, zipRelative: string, approved: boolean) {
  return invoke<ComponentInstallResult>("stage_development_component", { group, zipRelative, approved });
}

export interface SubtitleCue {
  start: number;
  end: number;
  text: string;
}

export interface SubtitleDocumentDto {
  relative: string;
  format: string;
  encoding: string;
  fps?: string;
  sha256: string;
  cues: SubtitleCue[];
  issues: Record<string, string[]>;
}

export type SubtitleTransformRequest =
  | { kind: "lineWrap"; width: number; indices?: number[] }
  | { kind: "replace"; search: string; replacement: string; caseSensitive: boolean; wholeWord: boolean; indices?: number[] }
  | { kind: "twoPoints"; sourceFirst: number; targetFirst: number; sourceLast: number; targetLast: number }
  | { kind: "shift"; offsetMs: number }
  | { kind: "fpsConvert"; sourceFps: string; targetFps: string };

export async function openDevelopmentSubtitle(relative: string, fps?: string) {
  return invoke<SubtitleDocumentDto>("open_development_subtitle", { relative, fps });
}

export interface SelectedSubtitleResponse {
  selectionId: number;
  document: SubtitleDocumentDto;
  previewVideo?: StudioVideoPreviewDto;
  availableFiles?: string[];
  activeFileIndex?: number;
  embeddedMkvTarget?: string;
}

export interface EmbedStudioMkvResult {
  outputPath: string;
  replacedInPlace: boolean;
  sha256: string;
}

export function embedStudioSubtitleToMkv(selectionId: number, cues: SubtitleCue[]) {
  return invoke<EmbedStudioMkvResult>("embed_studio_subtitle_to_mkv", { selectionId, cues });
}

export function openSelectedSubtitle(fps?: string, secondary?: boolean) {
  return invoke<SelectedSubtitleResponse>("open_selected_subtitle", { fps, secondary });
}

export function openDroppedSubtitle(id: number, fps?: string) {
  return invoke<SelectedSubtitleResponse>("open_dropped_subtitle", { id, fps });
}

export function switchSelectedSubtitleBatchItem(index: number, fps?: string) {
  return invoke<SelectedSubtitleResponse>("switch_selected_subtitle_batch_item", { index, fps });
}

export function saveSelectedSubtitlePair(
  columns: { selectionId: number; expectedSha256: string; cues: SubtitleCue[] }[],
) {
  return invoke<string[]>("save_selected_subtitle_pair", { columns });
}

export function openSubtitleReference(fps?: string) {
  return invoke<SubtitleDocumentDto>("open_subtitle_reference", { fps });
}

export type SubtitleOutputEncoding = "utf-8" | "utf-8-sig" | "utf-16le" | "utf-16be" | "cp1254";

export type SubtitleExportFormat = "srt" | "vtt" | "ass" | "ssa" | "sub" | "sbv" | "lrc" | "ttml" | "txt";

export interface SeasonSubtitleBatchResult {
  processed: number;
  modified: number;
  failed: number;
  summary: string;
}

export function batchProcessSeasonSubtitles(
  mode: "utf8" | "tdk" | "shift" | "fps",
  options?: { offsetMs?: number; sourceFps?: number; targetFps?: number },
) {
  return invoke<SeasonSubtitleBatchResult>("batch_process_season_subtitles", {
    mode,
    ...(options?.offsetMs !== undefined ? { offsetMs: options.offsetMs } : {}),
    ...(options?.sourceFps !== undefined ? { sourceFps: options.sourceFps } : {}),
    ...(options?.targetFps !== undefined ? { targetFps: options.targetFps } : {}),
  });
}

export function writeSelectedSubtitle(
  selectionId: number, expectedSha256: string, cues: SubtitleCue[], format?: SubtitleExportFormat,
  encoding?: SubtitleOutputEncoding,
) {
  return invoke<string>("write_selected_subtitle", { selectionId, expectedSha256, cues, format,
    ...(encoding ? { encoding } : {}),
  });
}

export function saveTranslatedSubtitleAs(
  cues: SubtitleCue[],
  defaultName: string,
  format: SubtitleExportFormat,
  encoding?: SubtitleOutputEncoding,
) {
  return invoke<string>("save_translated_subtitle_as", {
    cues,
    defaultName,
    format,
    ...(encoding ? { encoding } : {}),
  });
}

export function saveSelectedSubtitleInPlace(
  selectionId: number,
  expectedSha256: string,
  cues: SubtitleCue[],
  confirmed: boolean,
  encoding?: SubtitleOutputEncoding,
) {
  return invoke<{ fileName: string; sha256: string }>("save_selected_subtitle_in_place", {
    selectionId,
    expectedSha256,
    cues,
    confirmed,
    ...(encoding ? { encoding } : {}),
  });
}

export interface StudioVideoPreviewDto {
  url: string;
  token?: string;
  fileName: string;
  durationMs: number;
  transcoded: boolean;
  fallbackAvailable?: boolean;
  clipOffsetMs?: number;
  clipDurationMs?: number;
  nativePlayer?: boolean;
  videoFps?: string | null;
}

export function selectStudioPreviewVideo(selectionId?: number, pairing?: boolean) {
  return invoke<StudioVideoPreviewDto>("select_studio_preview_video", pairing ? { pairing } : selectionId === undefined ? undefined : { selectionId });
}

export function previewPairingVideo(videoName: string) {
  return invoke<StudioVideoPreviewDto>("preview_pairing_video", { videoName });
}

export function transcodeStudioPreviewVideo(token: string) {
  return invoke<StudioVideoPreviewDto>("transcode_studio_preview_video", { token });
}

export function seekStudioPreviewVideo(token: string, startMs: number) {
  return invoke<StudioVideoPreviewDto>("seek_studio_preview_video", { token, startMs });
}

export function detectNativeVideoEngine() {
  return invoke<NativePlayerEngineDto>("detect_native_video_engine");
}

export function nativeVideoOpen(token: string, startMs: number, autoPlay: boolean, cues?: SubtitleCue[]) {
  return invoke<void>("native_video_open", { token, startMs, autoPlay, cues });
}

export function nativeVideoSetBounds(x: number, y: number, width: number, height: number, visible: boolean) {
  return invoke<void>("native_video_set_bounds", { x, y, width, height, visible });
}

export function nativeVideoSeek(timeMs: number, autoPlay: boolean) {
  return invoke<void>("native_video_seek", { timeMs, autoPlay });
}

export function nativeVideoSetPause(paused: boolean) {
  return invoke<void>("native_video_set_pause", { paused });
}

export function nativeVideoSetAudioTrack(id: number) {
  return invoke<void>("native_video_set_audio_track", { id });
}

export function nativeVideoSetVolume(volume: number) {
  return invoke<void>("native_video_set_volume", { volume });
}

export function nativeVideoSetRate(rate: number) {
  return invoke<void>("native_video_set_rate", { rate });
}

export function nativeVideoGetStatus() {
  return invoke<NativeVideoStatusDto>("native_video_get_status");
}

export function nativeVideoClose() {
  return invoke<void>("native_video_close");
}

export function nativeVideoUpdateSubtitles(cues: SubtitleCue[]) {
  return invoke<void>("native_video_update_subtitles", { cues });
}

export interface PosterTargetFolderDto {
  id?: number;
  name: string;
  inferredQuery: string;
  inferredYear: string;
  inferredKind?: "Dizi" | "Mini Dizi" | "Belgesel" | "Animasyon" | "Film";
  hasIcon: boolean;
}

export interface TmdbPosterItemDto {
  id: number;
  title: string;
  originalTitle?: string | null;
  year: string;
  overview: string;
  posterPath?: string | null;
}

export function selectPosterTargetFolder() {
  return invoke<PosterTargetFolderDto>("select_poster_target_folder");
}

export function suggestLastPosterFolder() {
  return invoke<PosterTargetFolderDto | null>("suggest_last_poster_folder");
}

export function selectDroppedPosterFolder(id: number) {
  return invoke<PosterTargetFolderDto>("select_dropped_poster_folder", { id });
}

export function openNamingItemInMkv(source: string) {
  return invoke<ReleaseMkvAnalysisDto[]>("open_naming_item_in_mkv", { source });
}

export function openReleaseMkvFolder(fileId: number) {
  return invoke<void>("open_release_mkv_folder", { fileId });
}

export function openSelectedSubtitleFolder(selectionId: number) {
  return invoke<void>("open_selected_subtitle_folder", { selectionId });
}

export function searchTmdbPosters(query: string, kind: "Dizi" | "Film", year?: string) {
  return invoke<TmdbPosterItemDto[]>("search_tmdb_posters", {
    query,
    kind,
    year: year?.trim() || undefined,
  });
}

export function searchSeriesPoster(
  query: string,
  year: string,
  candidate?: YearLookupCandidateDto,
  movie?: boolean,
) {
  return invoke<ArchiveSeriesYearsDto>("lookup_archive_series_years", {
    title: query,
    year: year || undefined,
    selectedSource: candidate?.source,
    selectedId: candidate?.id,
    ...(movie ? { movie: true } : {}),
  });
}

export interface TmdbPosterGalleryItemDto {
  posterPath: string;
  lang?: string | null;
  thumbDataUrl: string;
}

export function fetchTmdbPosterGallery(tmdbId: number, kind: string) {
  return invoke<TmdbPosterGalleryItemDto[]>("fetch_tmdb_poster_gallery", { tmdbId, kind });
}

export function fetchTmdbPosterPreview(posterPath: string) {
  return invoke<string>("fetch_tmdb_poster_preview", { posterPath });
}

export function applyPosterFolderIcon(
  pngBytes: number[],
  tmdbId: number,
  title: string,
  posterProvider?: "tvmaze" | "tmdb" | "custom",
  folderId?: number,
) {
  return invoke<void>("apply_poster_folder_icon", {
    pngBytes,
    tmdbId,
    title,
    ...(posterProvider ? { posterProvider } : {}),
    ...(folderId !== undefined ? { folderId } : {}),
  });
}

export function restorePosterFolderIcon(folderId?: number) {
  return invoke<void>("restore_poster_folder_icon", {
    ...(folderId !== undefined ? { folderId } : {}),
  });
}

export interface EnrichedPosterMetadataDto {
  imdbId?: string | null;
  imdbRating?: string | null;
  imdbVotes?: string | null;
  translatedOverview?: string | null;
  mediaLabel?: string | null;
  genres?: string | null;
  network?: string | null;
  tmdbRating?: string | null;
}

export interface TmdbQuickDetailDto {
  mediaLabel?: string | null;
  genres?: string | null;
  network?: string | null;
  tmdbRating?: string | null;
  overview?: string | null;
}

export function fetchTmdbQuickDetail(providerId: number, kind: "Dizi" | "Film") {
  return invoke<TmdbQuickDetailDto | null>("fetch_tmdb_quick_detail", { providerId, kind });
}

export function openImdbPage(imdbId: string) {
  return invoke<void>("open_imdb_page", { imdbId });
}

export function enrichPosterMetadata(params: {
  overview?: string;
  imdbId?: string | null;
  provider?: string;
  providerId?: number;
  kind?: "Dizi" | "Film";
}) {
  return invoke<EnrichedPosterMetadataDto>("enrich_poster_metadata", {
    overview: params.overview || undefined,
    imdbId: params.imdbId || undefined,
    provider: params.provider || undefined,
    providerId: params.providerId,
    kind: params.kind || undefined,
  });
}

export interface NativeTurkishProposalDto {
  index: number;
  cue: number;
  category: string;
  phrase: string;
  choices: string[];
  start: number;
  end: number;
  decision: string;
  replacement: string;
  note: string;
}

export interface NativeTurkishReviewReportDto {
  rulesetId: string;
  proposals: NativeTurkishProposalDto[];
  reviewFindings: SubtitleQualityFinding[];
}

export function inspectNativeTurkishSubtitle(cues: SubtitleCue[], stemHint?: string) {
  return invoke<NativeTurkishReviewReportDto>("inspect_native_turkish_subtitle", { cues, stemHint });
}

export function applyNativeTurkishProposals(cues: SubtitleCue[], proposals: NativeTurkishProposalDto[]) {
  return invoke<SubtitleCue[]>("apply_native_turkish_proposals", { cues, proposals });
}

export interface WordDiagnosisDto {
  available: boolean;
  turkishProofing: boolean;
  status: string;
  detail: string;
}

export function diagnoseWordSubtitleConnection() {
  return invoke<WordDiagnosisDto>("diagnose_word_subtitle_connection");
}

export function inspectWordSubtitleCues(cues: SubtitleCue[]) {
  return invoke<NativeTurkishProposalDto[]>("inspect_word_subtitle_cues", { cues });
}

export type TranslationProviderId = "gemini" | "microsoft_translator" | "deepl";

export interface TranslationSessionStatusDto {
  active: boolean;
  provider: TranslationProviderId | null;
  hasRegion: boolean;
}

export function getTranslationSessionStatus() {
  return invoke<TranslationSessionStatusDto>("get_translation_session_status");
}

export function setTranslationSessionKey(
  provider: TranslationProviderId,
  apiKey: string,
  region?: string,
) {
  return invoke<TranslationSessionStatusDto>("set_translation_session_key", {
    provider,
    apiKey,
    region,
  });
}

export function clearTranslationSessionKey() {
  return invoke<TranslationSessionStatusDto>("clear_translation_session_key");
}

export function translateSubtitleCuesSession(
  cues: SubtitleCue[],
  indices: number[],
  targetLang = "tr",
) {
  return invoke<SubtitleCue[]>("translate_subtitle_cues_session", {
    cues,
    indices,
    targetLang,
  });
}

export interface SingleAutoSyncResultDto {
  videoName: string;
  state: string;
  offsetMs?: number | null;
  scale?: number | null;
  reasons: string[];
  proposedCues?: SubtitleCue[] | null;
}

export function analyzeSelectedAutoSync(cues: SubtitleCue[], previewToken?: string) {
  return invoke<SingleAutoSyncResultDto>("analyze_selected_auto_sync", { cues, ...(previewToken ? { previewToken } : {}) });
}

export interface BatchAutoSyncRowDto {
  subtitleName: string;
  videoName: string;
  state: string;
  offsetMs?: number | null;
  scale?: number | null;
  detail: string;
  stagedName?: string | null;
}

export interface BatchAutoSyncReportDto {
  folder: string;
  items: BatchAutoSyncRowDto[];
  readyCount: number;
}

export function analyzeBatchAutoSync() {
  return invoke<BatchAutoSyncReportDto>("analyze_batch_auto_sync");
}

export function publishBatchAutoSync(subtitleNames: string[]) {
  return invoke<string[]>("publish_batch_auto_sync", { subtitleNames });
}

export interface SubtitlePairingRowDto {
  sourceName: string;
  episode?: string | null;
  videoName?: string | null;
  targetName?: string | null;
  state: string;
  blocked: boolean;
}

export interface SubtitlePairingPreviewDto {
  folder: string;
  videos: string[];
  rows: SubtitlePairingRowDto[];
  readyMoves: number;
}

export function addSubtitlePairingSources(dropId?: number) {
  return invoke<void>("add_subtitle_pairing_sources", { dropId });
}

export function previewSelectedSubtitlePairing(options: {
  pickNewFolder: boolean;
  clearSources?: boolean;
  preserveLanguage: boolean;
  preserveForced: boolean;
  preserveSdh: boolean;
  renameVideo: boolean;
  manualOverrides?: Record<string, string>;
}) {
  return invoke<SubtitlePairingPreviewDto>("preview_selected_subtitle_pairing", options);
}

export interface BatchInsertSrtResultDto {
  folder: string;
  updatedCount: number;
  skippedCount: number;
  files: string[];
}

export function batchInsertTextToSelectedSrts(options: {
  text: string;
  position: "start" | "end" | "custom";
  startMs?: number;
  endMs?: number;
  inPlace: boolean;
}) {
  return invoke<BatchInsertSrtResultDto>("batch_insert_text_to_selected_srts", options);
}

export function applySelectedSubtitlePairing(options: {
  preserveLanguage: boolean;
  preserveForced: boolean;
  preserveSdh: boolean;
  renameVideo: boolean;
  manualOverrides?: Record<string, string>;
}) {
  return invoke<{ moved: number; journalsLeft: number; extractsLeft: number }>("apply_selected_subtitle_pairing", options);
}

export interface StudioDraftSessionDto {
  sourceName: string;
  expectedSha256: string;
  selectedIndex: number;
  cues: SubtitleCue[];
  proposals: NativeTurkishProposalDto[];
}

export function saveStudioDraftSession(draft: StudioDraftSessionDto) {
  return invoke<string>("save_studio_draft_session", { draft });
}

export function loadStudioDraftSession(currentSha256?: string) {
  return invoke<StudioDraftSessionDto>("load_studio_draft_session", { currentSha256 });
}

export interface LiveSystemMetricsDto {
  systemCpuPercent: number;
  processCpuPercent: number;
  processRamMb: number;
  systemUsedRamMb: number;
  systemTotalRamMb: number;
  systemMemoryLoadPercent: number;
}

export interface ReleaseJobEntryDto {
  id: string;
  title: string;
  state: "active" | "done" | "failed" | "cancelled";
  detail: string;
  updatedAt: string;
  updatedDate?: string;
}

export interface ReleaseOperationsSnapshotDto {
  entries: ReleaseJobEntryDto[];
  activeCount: number;
  doneCount: number;
  failedCount: number;
  cancelledCount: number;
  metrics: LiveSystemMetricsDto;
}

export function getReleaseOperationsSnapshot() {
  return invoke<ReleaseOperationsSnapshotDto>("get_release_operations_snapshot");
}

export function cancelReleaseOperation(taskId?: string) {
  return invoke<boolean>("cancel_release_operation", { taskId });
}

export function clearReleaseOperationHistory() {
  return invoke<void>("clear_release_operation_history");
}

export interface ReleaseMkvAnalysisDto {
  fileId?: number;
  name: string;
  durationSeconds: number | null;
  fileSizeBytes?: number | null;
  tracks: MediaTrack[];
  subtitlePlan?: SubtitlePlan;
  stagedSrtName?: string;
  stagedSrtLanguage?: string;
}

export interface ReleaseRemuxRequestDto {
  keptSubtitles: MediaTrack[];
  defaultSubtitleId?: number;
  defaultAudioId?: number;
  audioKept?: number[];
  trackNames?: Record<number, string>;
  trackLanguages?: Record<number, string>;
  embedStagedSrt: boolean;
  stagedSrtLanguage?: string;
  stagedSrtTitle?: string;
  normalizeAudioNames: boolean;
  keepBackup: boolean;
}

export function selectReleaseMkvTools() {
  return invoke<void>("select_release_mkv_tools");
}

export function selectReleaseFfmpegTools() {
  return invoke<void>("select_release_ffmpeg_tools");
}

export type MkvInput = "files" | "folder" | "zip" | "rar";

export function analyzeReleaseMkv(input: MkvInput = "files") {
  return invoke<ReleaseMkvAnalysisDto[]>("analyze_release_mkv", input === "files" ? undefined : { input });
}

export function analyzeDroppedMkv(id: number, existingFileIds?: number[]) {
  return invoke<ReleaseMkvAnalysisDto[]>(
    "analyze_dropped_mkv",
    existingFileIds && existingFileIds.length > 0 ? { id, existingFileIds } : { id },
  );
}

export interface StagedEmbedSubtitleDto {
  fileName: string;
  sha256: string;
  language?: string;
  matchedItems?: Array<{
    fileId: number;
    fileName: string;
    sha256: string;
    language?: string;
  }>;
}

export interface StudioBridgeExtract {
  dropId: number;
  path: string;
  fileName: string;
}

export function extractMkvSubtitleForStudio(fileId: number, trackId: number) {
  return invoke<StudioBridgeExtract>("extract_mkv_subtitle_for_studio", { fileId, trackId });
}

export function stageMkvEmbedSrtPath(fileId: number, path: string) {
  return invoke<StagedEmbedSubtitleDto>("stage_mkv_embed_srt_path", { fileId, path });
}

export function matchFolderSubtitlesForMkv(fileId: number, allFileIds?: number[]) {
  return invoke<StagedEmbedSubtitleDto>("match_folder_subtitles_for_mkv", {
    fileId,
    ...(allFileIds && allFileIds.length > 0 ? { allFileIds } : {}),
  });
}

export function selectReleaseMkvEmbedSrt(fileId: number, sameName = false, allFileIds?: number[]) {
  return invoke<StagedEmbedSubtitleDto>("select_release_mkv_embed_srt", {
    fileId,
    ...(sameName ? { sameName } : {}),
    ...(allFileIds && allFileIds.length > 1 ? { allFileIds } : {}),
  });
}

export function applyReleaseMkvRemux(
  fileId: number,
  request: ReleaseRemuxRequestDto,
  confirmed: boolean,
) {
  return invoke<{ result: RemuxResult; updatedTracks: MediaTrack[]; outputPath?: string | null }>("apply_release_mkv_remux", {
    fileId,
    request,
    confirmed,
  });
}

export function syncReleaseMkvTitle(fileId: number) {
  return invoke<TitleSyncResult>("sync_release_mkv_title", { fileId });
}

export function extractReleaseMkvTracks(fileId: number, tracks: { trackId: number; formatName: string }[]) {
  return invoke<{ folder: string; completed: number[]; errors: string[]; cancelled: boolean }>(
    "extract_release_mkv_tracks", { fileId, tracks },
  );
}

export function extractReleaseMkvTrack(fileId: number, trackId: number, formatName: string) {
  return invoke<ExportResult>("extract_release_mkv_track", { fileId, trackId, formatName });
}

export function clipReleaseMkvVideo(
  fileId: number,
  startMs: number,
  endMs: number,
  formatName: string,
) {
  return invoke<ExportResult>("clip_release_mkv_video", {
    fileId,
    startMs,
    endMs,
    formatName,
  });
}

export function mergeReleaseMkvTracks(items: Array<{ fileId: number; trackId: number }>) {
  return invoke<ExportResult>("merge_release_mkv_tracks", { items });
}

export interface RecoveryJournalEntryDto {
  id: string;
  kind: "rename" | "legacy";
  source: string;
  target: string;
  status: "committed" | "undone" | "review";
  canUndo: boolean;
}

export interface ReleaseRecoveryScanDto {
  folder: string;
  remnants: RecoveryFinding[];
  journals: RecoveryJournalEntryDto[];
}

export function scanReleaseRecoveryFolder(pickNewFolder: boolean) {
  return invoke<ReleaseRecoveryScanDto>("scan_release_recovery_folder", { pickNewFolder });
}

export function exportReleaseRecoveryCsv() {
  return invoke<string>("export_release_recovery_csv");
}

export function previewReleaseBackupRestore(backupFile: string) {
  return invoke<RestorePreviewPlan>("preview_release_backup_restore", { backupFile });
}

export function applyReleaseBackupRestore(plan: RestorePreviewPlan, confirmed: boolean) {
  return invoke<string>("apply_release_backup_restore", { plan, confirmed });
}

export function undoReleaseRecoveryJournal(id: string) {
  return invoke<string>("undo_release_recovery_journal", { id });
}

export async function transformDevelopmentCues(cues: SubtitleCue[], transform: SubtitleTransformRequest) {
  return invoke<SubtitleCue[]>("transform_development_cues", { cues, transform });
}

export async function saveDevelopmentSubtitleVersioned(relative: string, expectedSha256: string, cues: SubtitleCue[]) {
  return invoke<string>("save_development_subtitle_versioned", { relative, expectedSha256, cues });
}

export async function exportDevelopmentSubtitle(
  sourceRelative: string,
  targetRelative: string,
  cues: SubtitleCue[],
  assOptions?: Record<string, unknown>,
  indices?: number[],
) {
  return invoke<string>("export_development_subtitle", {
    sourceRelative,
    targetRelative,
    cues,
    assOptions,
    indices,
  });
}

export interface OverlapSuggestionDto {
  proposed: SubtitleCue[];
  remaining: [number, number][];
}

export interface SubtitleQualityFinding {
  tur: string;
  baslangicMs: number;
  bitisMs: number;
  aciklama: string;
  hedefSatirlari: number[];
  onem: string;
}

export function inspectSubtitleQuality(cues: SubtitleCue[]) {
  return invoke<SubtitleQualityFinding[]>("inspect_subtitle_quality", { cues });
}

export interface SubtitleComparisonSummaryDto {
  matches: Array<{
    kaynak: number[];
    hedef: number[];
    durum: string;
    guven: string;
    baslangicMs: number;
    bitisMs: number;
  }>;
  missingCandidates: Array<{
    eslesmeIndisi: number;
    tur: string;
    aciklama: string;
    kaynakSatirlari: number[];
    hedefSatirlari: number[];
    baslangicMs: number;
    bitisMs: number;
  }>;
  offsetSuggestion?: {
    kaymaMs: number;
    baslangictaEslesen: number;
    onerilenEslesen: number;
    aciklama: string;
  };
  timebaseWarnings: Array<{
    tur: string;
    aciklama: string;
    onerilenOlcek?: number;
  }>;
  targetQuality: SubtitleQualityFinding[];
  mergedReview: Array<{
    tur: string;
    kaynak: string;
    baslangicMs: number;
    bitisMs: number;
    aciklama: string;
    baglantili: boolean;
  }>;
}

export async function suggestDevelopmentOverlaps(cues: SubtitleCue[]) {
  return invoke<OverlapSuggestionDto>("suggest_development_overlaps", { cues });
}

export async function compareDevelopmentSubtitles(
  sourceCues: SubtitleCue[],
  targetCues: SubtitleCue[],
  offsetMs?: number,
  scale?: number,
) {
  return invoke<SubtitleComparisonSummaryDto>("compare_development_subtitles", {
    sourceCues,
    targetCues,
    offsetMs,
    scale,
  });
}

interface SubtitleSeasonAudit {
    schema: string;
    summary: {
      episodes: number;
      videos: number;
      trSubtitles: number;
      sourceSubtitles: number;
      qualityIssues: number;
      translationCandidates: number;
    };
}

export function auditDevelopmentSeason(subfolder?: string) {
  return invoke<SubtitleSeasonAudit>("audit_development_season", { subfolder });
}

export function auditSelectedSubtitleSeason() {
  return invoke<SubtitleSeasonAudit>("audit_selected_subtitle_season");
}

export interface DualSaveColumnRequest {
  relative: string;
  expectedSha256: string;
  cues: SubtitleCue[];
  isWorkingCopy?: boolean;
}

export interface WaveformSummaryDto {
  durationMs: number;
  peaks: number[];
  rms: number[];
}

export function selectWaveformTools() {
  return invoke<void>("select_waveform_tools");
}

export function extractSelectedWaveform(previewToken?: string, bins = 800, audioOrdinal?: number) {
  return invoke<WaveformSummaryDto>("extract_selected_waveform", { bins, ...(previewToken ? { previewToken, audioOrdinal } : {}) });
}

export function placeWaveformBoundary(cue: SubtitleCue, boundary: "start" | "end", timeMs: number, durationMs: number) {
  return invoke<SubtitleCue>("place_waveform_boundary", { cue, boundary, timeMs, durationMs });
}

export async function saveDevelopmentDualSubtitles(columns: DualSaveColumnRequest[]) {
  return invoke<string[]>("save_development_dual_subtitles", { columns });
}

export async function extractDevelopmentWaveform(videoRelative: string, maxBins = 400) {
  return invoke<WaveformSummaryDto>("extract_development_waveform", { videoRelative, maxBins });
}

export interface OperationCenterSnapshot {
  activeStatus: string;
  activeTaskIds: string[];
  entries: Array<{
    taskId: string;
    state: string;
    stateLabel: string;
    message: string;
  }>;
}

export interface RecoveryFinding {
  file: string;
  kind: string;
  token: string;
  original: string;
  size: number;
  status: string;
  mkv_durumu: string;
  video_izi: number;
  ses_izi: number;
  altyazi_izi: number;
  aciklama: string;
}

export interface RestorePreviewPlan {
  backup: string;
  destination: string;
  size: number;
  mtimeNs: number;
  tracks: [number, number, number];
  sha256: string;
  detail: string;
}

export async function getDevelopmentOperations() {
  return invoke<OperationCenterSnapshot>("get_development_operations");
}

export async function cancelDevelopmentOperation(taskId: string) {
  return invoke<boolean>("cancel_development_operation", { taskId });
}

export async function scanDevelopmentRecovery() {
  return invoke<RecoveryFinding[]>("scan_development_recovery");
}

export async function previewDevelopmentRestore(backupRelative: string) {
  return invoke<RestorePreviewPlan>("preview_development_restore", { backupRelative });
}

export async function applyDevelopmentRestore(plan: RestorePreviewPlan) {
  return invoke<string>("apply_development_restore", { plan });
}

export interface AppPreferencesDto {
  theme: string;
  window: string;
  start_page: string;
  recursive: boolean;
  poster_auto: boolean;
  subtitle_tags: boolean;
  mkv_log: boolean;
  mkv_backup: boolean;
  ui_font_size: string;
  subtitle_preview_size: string;
  subtitle_preview_contrast: boolean;
  archive_root: string;
  last_width: number;
  last_height: number;
  last_maximized: boolean;
  [key: string]: unknown;
}

export interface ReleasePreferences {
  theme: "Açık" | "Koyu";
  fontSize: "Küçük" | "Normal" | "Büyük";
  startPage:
    | "Arşiv Yöneticisi"
    | "Arşiv & İsimlendirme"
    | "İsimlendirme"
    | "Arşiv Düzenleyici"
    | "Altyazı Stüdyosu"
    | "MKV Merkezi"
    | "İşlem Merkezi"
    | "Kurtarma Merkezi";
  window?: "Dar" | "Kompakt" | "Geniş" | "Ekranı kapla" | "Son boyutu hatırla";
  subtitlePreviewSize?: "Normal" | "Büyük" | "Çok büyük";
  subtitlePreviewContrast?: boolean;
  recursive?: boolean;
  subtitleTags?: boolean;
  mkvBackup?: boolean;
  mkvLog?: boolean;
  deleteSourceArchives?: boolean;
  archiveCleanupMode?: "permanent" | "recycle";
}

export interface ReleaseTrustInfoDto {
  trustedSigningPublicKey: string;
  repository: string;
  baseVersion: string;
  openComponentsOnStartup: boolean;
}

export interface OnlineUpdateCheckDto {
  status: string;
  currentVersion: string;
  latestVersion?: string | null;
  verifiedInstaller?: VerifiedInstallerItemDto | null;
}

export function getReleaseTrustInfo() {
  return invoke<ReleaseTrustInfoDto>("get_release_trust_info");
}

export function checkReleaseOnlineUpdates() {
  return invoke<OnlineUpdateCheckDto>("check_release_online_updates");
}

export function downloadReleaseInstaller(expectedVersion: string, expectedSha256: string) {
  return invoke<string>("download_release_installer", { expectedVersion, expectedSha256 });
}

export function verifyReleaseSignedManifest(
  release: Record<string, unknown>,
  manifestAscii: string,
  signatureHex: string,
) {
  return invoke<VerifiedInstallerItemDto>("verify_release_signed_manifest", {
    release,
    manifestAscii,
    signatureHex,
  });
}

export function scanReleaseComponents(includeSystem: boolean) {
  return invoke<MediaComponentsSummary>("scan_release_components", { includeSystem });
}

export function installReleaseComponentZip(group: string, approved: boolean) {
  return invoke<ComponentInstallResult>("install_release_component_zip", { group, approved });
}

export function loadReleasePreferences() {
  return invoke<ReleasePreferences>("load_release_preferences");
}

export function getWindowsContextMenuStatus() {
  return invoke<boolean>("get_windows_context_menu_status");
}

export function setWindowsContextMenu(enabled: boolean) {
  return invoke<boolean>("set_windows_context_menu", { enabled });
}

export function saveReleasePreferences(preferences: ReleasePreferences) {
  return invoke<ReleasePreferences>("save_release_preferences", { preferences });
}

export function importReleaseUserData() {
  return invoke<{ summary: { copied: number; existing: number; failed: number }; preferences: ReleasePreferences }>(
    "import_release_user_data",
  );
}

export type ReleaseService = "tmdb" | "omdb" | "google" | "opensubtitles" | "tvdb" | "deepl" | "microsoft";
export type ServiceKeyStatus = "missing" | "stored" | "unreadable";

export interface OpenSubtitlesResultDto {
  fileId: number;
  fileName: string;
  language: string;
  release: string;
  downloadCount: number;
  fps: number;
  hearingImpaired: boolean;
}

export interface OpenSubtitlesSearchOptions {
  tmdbId?: number;
  mediaType?: "tv" | "movie";
  seasonNumber?: number;
  episodeNumber?: number;
}

export function searchOpenSubtitles(
  query: string,
  language = "tr",
  options?: OpenSubtitlesSearchOptions,
) {
  return invoke<OpenSubtitlesResultDto[]>("search_opensubtitles", {
    query,
    language,
    ...(options?.tmdbId !== undefined ? { tmdbId: options.tmdbId } : {}),
    ...(options?.mediaType ? { mediaType: options.mediaType } : {}),
    ...(options?.seasonNumber !== undefined ? { seasonNumber: options.seasonNumber } : {}),
    ...(options?.episodeNumber !== undefined ? { episodeNumber: options.episodeNumber } : {}),
  });
}

export function downloadOpenSubtitlesSubtitle(
  fileId: number,
  fileName: string,
  targetVideoName?: string,
) {
  return invoke<string>("download_opensubtitles_subtitle", {
    fileId,
    fileName,
    ...(targetVideoName ? { targetVideoName } : {}),
  });
}

export interface BatchOpenSubtitlesResultDto {
  downloaded: number;
  skipped: number;
  notFound: string[];
  errors: string[];
}

export function downloadOpenSubtitlesForPairing(videoNames: string[], language: string) {
  return invoke<BatchOpenSubtitlesResultDto>("download_opensubtitles_for_pairing", {
    videoNames,
    language,
  });
}

export interface TvdbSeriesHitDto {
  tvdbId: string;
  name: string;
  year: string;
  overview: string;
}

export function searchTvdbSeries(query: string) {
  return invoke<TvdbSeriesHitDto[]>("search_tvdb_series", { query });
}

export function loadReleaseServiceKeys() {
  return invoke<Record<ReleaseService, ServiceKeyStatus>>("load_release_service_keys");
}

export function saveReleaseServiceKey(service: ReleaseService, token: string) {
  return invoke<ServiceKeyStatus>("save_release_service_key", { service, token });
}

export function removeReleaseServiceKey(service: ReleaseService) {
  return invoke<ServiceKeyStatus>("remove_release_service_key", { service });
}

export function copyReleaseServiceKey(service: ReleaseService) {
  return invoke<void>("copy_release_service_key", { service });
}

export function revealReleaseServiceKey(service: ReleaseService) {
  return invoke<string>("reveal_release_service_key", { service });
}

export interface SettingsSummaryDto {
  preferences: AppPreferencesDto;
  trustedSigningPublicKey: string;
  repository: string;
  baseVersion: string;
  hasTmdbToken: boolean;
  hasOmdbToken: boolean;
}

export interface VerifiedInstallerItemDto {
  version: string;
  tag: string;
  name: string;
  url: string;
  size: number;
  sha256: string;
}

export async function loadDevelopmentPreferences() {
  return invoke<SettingsSummaryDto>("load_development_preferences");
}

export async function saveDevelopmentPreferences(preferences: Record<string, unknown>) {
  return invoke<AppPreferencesDto>("save_development_preferences", { preferences });
}

export async function saveDevelopmentDpapiToken(keyName: "tmdb" | "omdb", token: string) {
  return invoke<boolean>("save_development_dpapi_token", { keyName, token });
}

export async function migrateDevelopmentLegacyUserdata() {
  return invoke<number>("migrate_development_legacy_userdata");
}

export async function verifyDevelopmentReleaseManifest(
  release: Record<string, unknown>,
  manifestAscii: string,
  signatureHex: string,
) {
  return invoke<VerifiedInstallerItemDto>("verify_development_release_manifest", {
    release,
    manifestAscii,
    signatureHex,
  });
}

export interface SubtitleRecapBatch {
  id: number;
  files: { name: string; cues: SubtitleCue[] }[];
}

export function previewSubtitleRecapBatch() {
  return invoke<SubtitleRecapBatch>("preview_subtitle_recap_batch");
}

export function applySubtitleRecapBatch(id: number, files: { index: number; changes: { index: number; text: string }[] }[]) {
  return invoke<{ source: string; output: string | null; error: string | null }[]>("apply_subtitle_recap_batch", { id, files });
}
