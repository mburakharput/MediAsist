export interface AppInfo {
  schemaVersion: 1;
  appName: string;
  buildVersion: string;
  migrationStage: "shell";
}

export interface ArchiveSummary {
  schemaVersion: 1;
  files: number;
  bytes: string;
  issues: number;
  sample: { path: string; bytes: string }[];
  videoFiles: number;
  mediaGroupCount: number;
  mediaGroups: ArchiveMediaGroup[];
  cacheUnreadable?: boolean;
}

export interface ArchiveMediaGroup {
  key: string;
  title: string;
  year: string;
  series: boolean;
  files: number;
  episodes: number;
  cachedCoverage?: EpisodeCoverage;
}

interface EpisodeCoverage {
  expected: number;
  missingCount: number;
  missing: string[];
}

export interface ProviderSummary {
  schemaVersion: 1;
  tvmazeStatus: string;
  matchedTitle: string;
  imdbStatus: string;
  imdbRating: string;
  episodes: number;
  candidates: { id: number; name: string; premiered: string }[];
  warnings: number;
  coverage?: EpisodeCoverage | null;
}

export type AppErrorCode =
  | "invalid_input"
  | "io"
  | "conflict"
  | "external_tool"
  | "cancelled"
  | "internal";

export interface AppError {
  code: AppErrorCode;
  message: string;
  retryable: boolean;
}

export type TaskState = "queued" | "running" | "cancelled" | "succeeded" | "failed";

export interface TaskProgress {
  taskId: string;
  state: TaskState;
  completed: number | null;
  total: number | null;
  message: string;
}

export interface EventEnvelope<T> {
  schemaVersion: 1;
  eventId: string;
  payload: T;
}

export type AppEvent = {
  event: "task_progress";
  data: EventEnvelope<TaskProgress>;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isCount(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function isEpisodeCoverage(coverage: unknown): coverage is EpisodeCoverage {
  return isRecord(coverage) && isCount(coverage.expected)
    && isCount(coverage.missingCount) && coverage.missingCount <= coverage.expected
    && Array.isArray(coverage.missing)
    && coverage.missing.length <= Math.min(20, coverage.missingCount)
    && coverage.missing.every((entry: unknown) => typeof entry === "string" && /^S\d+E\d+$/.test(entry));
}

export function parseProviderSummary(value: unknown): ProviderSummary {
  if (
    !isRecord(value) || value.schemaVersion !== 1 ||
    !["tvmazeStatus", "matchedTitle", "imdbStatus", "imdbRating"].every((key) => typeof value[key] === "string") ||
    !isCount(value.episodes) || !isCount(value.warnings) ||
    !Array.isArray(value.candidates) || value.candidates.length > 20 ||
    !value.candidates.every((entry: unknown) =>
      isRecord(entry) && isCount(entry.id) && entry.id > 0 &&
      typeof entry.name === "string" && typeof entry.premiered === "string"
    )
  ) {
    throw new Error("Sağlayıcı yanıtı okunamadı.");
  }
  const coverage = value.coverage;
  if (coverage !== null && coverage !== undefined && !isEpisodeCoverage(coverage)) {
    throw new Error("Bölüm durumu okunamadı.");
  }
  return value as unknown as ProviderSummary;
}

export function parseArchiveSummary(value: unknown): ArchiveSummary {
  const bytes = (input: unknown): input is string =>
    typeof input === "string" && /^(0|[1-9][0-9]{0,38})$/.test(input);
  if (
    !isRecord(value) || value.schemaVersion !== 1 ||
    !isCount(value.files) || !isCount(value.issues) || !bytes(value.bytes) ||
    !isCount(value.videoFiles) || value.videoFiles > value.files ||
    (value.cacheUnreadable !== undefined && typeof value.cacheUnreadable !== "boolean") ||
    !isCount(value.mediaGroupCount) || value.mediaGroupCount > value.videoFiles ||
    !Array.isArray(value.mediaGroups) || value.mediaGroups.length > Math.min(value.mediaGroupCount, 20) ||
    !value.mediaGroups.every((group: unknown) => isRecord(group) &&
      typeof group.key === "string" && typeof group.title === "string" &&
      typeof group.year === "string" && typeof group.series === "boolean" &&
      isCount(group.files) && isCount(group.episodes) &&
      (group.cachedCoverage === undefined || isEpisodeCoverage(group.cachedCoverage))) ||
    !Array.isArray(value.sample) || value.sample.length > Math.min(value.files, 20) ||
    !value.sample.every((entry: unknown) =>
      isRecord(entry) && typeof entry.path === "string" && bytes(entry.bytes)
    )
  ) {
    throw new Error("Arşiv özeti okunamadı.");
  }
  return value as unknown as ArchiveSummary;
}

export function parseAppInfo(value: unknown): AppInfo {
  if (
    !isRecord(value) ||
    value.schemaVersion !== 1 ||
    value.appName !== "MediAsist" ||
    typeof value.buildVersion !== "string" ||
    value.migrationStage !== "shell"
  ) {
    throw new Error("Unsupported app-info contract.");
  }
  return value as unknown as AppInfo;
}

function isTaskState(value: unknown): value is TaskState {
  return value === "queued" || value === "running" || value === "cancelled" ||
    value === "succeeded" || value === "failed";
}

function isProgressValue(value: unknown): value is number | null {
  return value === null || (typeof value === "number" && Number.isSafeInteger(value) && value >= 0);
}

export function parseAppEvent(value: unknown): AppEvent {
  if (!isRecord(value) || value.event !== "task_progress" || !isRecord(value.data)) {
    throw new Error("Unsupported application event.");
  }
  const { data } = value;
  if (data.schemaVersion !== 1 || typeof data.eventId !== "string" || !isRecord(data.payload)) {
    throw new Error("Unsupported event envelope.");
  }
  const { payload } = data;
  if (
    typeof payload.taskId !== "string" ||
    !isTaskState(payload.state) ||
    !isProgressValue(payload.completed) ||
    !isProgressValue(payload.total) ||
    typeof payload.message !== "string"
  ) {
    throw new Error("Unsupported task-progress contract.");
  }
  return value as unknown as AppEvent;
}
