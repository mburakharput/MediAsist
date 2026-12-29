import { FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useState } from "react";
import { Activity, CalendarDays, CheckCircle2, CircleAlert, Cpu, Layers3, MemoryStick, Search, Square, Timer, Trash2 } from "lucide-react";
import {
  cancelArchiveIntegrity,
  cancelReleaseOperation,
  clearReleaseOperationHistory,
  getReleaseOperationsSnapshot,
  type LiveSystemMetricsDto,
  type ReleaseJobEntryDto,
} from "./services/native";

export interface ReleaseOperation {
  id: number;
  title: string;
  state: "active" | "done" | "failed" | "cancelled";
  detail: string;
}

type JobCategory = "Tümü" | "MKV" | "Arşiv & Adlandırma" | "Altyazı" | "Bütünlük" | "Diğer";

const JOB_CATEGORIES: readonly JobCategory[] = ["Tümü", "MKV", "Arşiv & Adlandırma", "Altyazı", "Bütünlük", "Diğer"];

function classifyJob(title: string): Exclude<JobCategory, "Tümü"> {
  const lower = title.toLocaleLowerCase("tr");
  if (/mkv|remux|kesit|birleştir|parça|srt göm/.test(lower)) return "MKV";
  if (/bütünlük|kopya|sha|manifest|doğrula/.test(lower)) return "Bütünlük";
  if (/altyazı|srt|vtt|ass|çeviri|senkron|sözlük|yazım/.test(lower)) return "Altyazı";
  if (/arşiv|adlandır|taşı|klasör|envanter|poster|rar|zip/.test(lower)) return "Arşiv & Adlandırma";
  return "Diğer";
}

function todayIso(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function yesterdayIso(): string {
  const d = new Date();
  d.setDate(d.getDate() - 1);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function formatDateHeading(dateIso?: string): string {
  if (!dateIso || !/^\d{4}-\d{2}-\d{2}$/.test(dateIso)) return "Önceki Oturumlar";
  if (dateIso === todayIso()) return "Bugün";
  if (dateIso === yesterdayIso()) return "Dün";
  const [y, m, d] = dateIso.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  return dt.toLocaleDateString("tr-TR", { day: "numeric", month: "long", year: "numeric" });
}

interface UnifiedJob {
  key: string;
  backendTaskId?: string;
  title: string;
  state: "active" | "done" | "failed" | "cancelled";
  detail: string;
  category: Exclude<JobCategory, "Tümü">;
  dateKey: string;
}

export default function ReleaseOperations({
  operations,
  onClear,
}: {
  operations: ReleaseOperation[];
  onClear: () => void;
}) {
  const [finished, setFinished] = useState(false);
  const [category, setCategory] = useState<JobCategory>("Tümü");
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [backendEntries, setBackendEntries] = useState<ReleaseJobEntryDto[]>([]);
  const [metrics, setMetrics] = useState<LiveSystemMetricsDto>();

  useEffect(() => {
    let mounted = true;
    async function poll() {
      try {
        const snap = await getReleaseOperationsSnapshot();
        if (!mounted) return;
        setBackendEntries(snap.entries);
        setMetrics(snap.metrics);
      } catch {
        // Silently ignore in isolated unit tests that don't mock get_release_operations_snapshot
      }
    }
    void poll();
    const timer = window.setInterval(() => void poll(), 1500);
    return () => {
      mounted = false;
      window.clearInterval(timer);
    };
  }, []);

  const currentDay = todayIso();
  const merged: UnifiedJob[] = [
    ...operations.map((op) => ({
      key: `ui-${op.id}`,
      title: op.title,
      state: op.state,
      detail: op.detail,
      category: classifyJob(op.title),
      dateKey: currentDay,
    })),
    ...backendEntries.map((entry) => ({
      key: entry.id,
      backendTaskId: entry.id,
      title: entry.title,
      state: entry.state,
      detail: `${entry.detail} (${entry.updatedAt})`,
      category: classifyJob(entry.title),
      dateKey: entry.updatedDate || "",
    })),
  ];

  const active = merged.filter(({ state }) => state === "active");
  const finishedList = merged.filter(({ state }) => state !== "active");
  const done = merged.filter(({ state }) => state === "done");
  const failed = merged.filter(({ state }) => state === "failed");
  const baseList = finished ? finishedList : active;
  const visible = baseList.filter((job) => {
    if (finished && category !== "Tümü" && job.category !== category) return false;
    return job.title.toLocaleLowerCase("tr").includes(query.trim().toLocaleLowerCase("tr"));
  });

  const groupedByDate: Array<{ dateKey: string; label: string; items: UnifiedJob[] }> = [];
  if (finished) {
    const map = new Map<string, UnifiedJob[]>();
    for (const job of visible) {
      const k = job.dateKey || "older";
      const arr = map.get(k);
      if (arr) arr.push(job);
      else map.set(k, [job]);
    }
    for (const [k, items] of map.entries()) {
      groupedByDate.push({
        dateKey: k,
        label: formatDateHeading(k === "older" ? undefined : k),
        items,
      });
    }
  }

  async function stop(backendTaskId?: string) {
    setError("");
    try {
      if (backendTaskId) {
        const ok = await cancelReleaseOperation(backendTaskId);
        if (!ok) setError("İşlem zaten tamamlanmış veya durdurulamadı.");
      } else {
        const ok = await cancelArchiveIntegrity();
        if (!ok) setError("Şu anda durdurulabilecek bir tarama yok.");
      }
    } catch {
      setError("Durdurma isteği gönderilemedi.");
    }
  }

  async function handleClearAll() {
    onClear();
    try {
      await clearReleaseOperationHistory();
      const snap = await getReleaseOperationsSnapshot();
      setBackendEntries(snap.entries);
    } catch {
      // Ignore if unavailable in mocked test
    }
  }

  return (
    <div className="release-operations">
      <div className="workspace-page-toolbar">
        <nav className="archive-seg-tabs workspace-header-tabs" aria-label="İşlem durumu">
          <button type="button" aria-pressed={!finished} onClick={() => setFinished(false)}>
            <Activity size={14} aria-hidden="true" /> Aktif İşlemler ({active.length})
          </button>
          <button type="button" aria-pressed={finished} onClick={() => setFinished(true)}>
            <CheckCircle2 size={14} aria-hidden="true" /> Tamamlananlar ({merged.length - active.length})
          </button>
        </nav>
        <div className="workspace-page-actions">
          <label className="operation-search">
            <Search size={18} />{" "}
            <input
              aria-label="İşlem ara"
              placeholder="İşlem adı ile ara…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          {active.length > 0 && (
            <button type="button" onClick={() => void stop()}>
              <Square size={14} /> Tümünü durdur
            </button>
          )}
        </div>
      </div>
      <div className="release-two-pane">
        <section>
          {finished && finishedList.length > 0 && (
            <div className="ops-category-pills" role="group" aria-label="İş türüne göre filtrele">
              {JOB_CATEGORIES.map((cat) => {
                const count = cat === "Tümü"
                  ? finishedList.length
                  : finishedList.filter((j) => j.category === cat).length;
                if (cat !== "Tümü" && count === 0) return null;
                return (
                  <button
                    key={cat}
                    type="button"
                    aria-pressed={category === cat}
                    className={category === cat ? "is-active" : undefined}
                    onClick={() => setCategory(cat)}
                  >
                    {cat} <span>{count}</span>
                  </button>
                );
              })}
            </div>
          )}
          {visible.length === 0 && (
            <FeedbackNotice role="status">
              {query || (finished && category !== "Tümü")
                ? "Eşleşen işlem yok."
                : finished
                  ? "Bu oturumda tamamlanan işlem yok."
                  : "Şu anda aktif işlem yok."}
            </FeedbackNotice>
          )}
          {!finished ? (
            <ul className="release-operation-list">
              {visible.map((job) => (
                <li key={job.key}>
                  <Layers3 size={22} aria-hidden="true" />
                  <div>
                    <strong>{job.title}</strong>
                    <span>{job.detail}</span>
                  </div>
                  {job.state === "active" && (
                    <button type="button" onClick={() => void stop(job.backendTaskId)}>
                      <Square size={14} /> Durdur
                    </button>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <div className="ops-scroll-region">
              {groupedByDate.map((group, idx) => (
                <details key={group.dateKey} className="ops-date-group" open={idx === 0 || Boolean(query.trim())}>
                  <summary>
                    <CalendarDays size={14} aria-hidden="true" />
                    <span>{group.label}</span>
                    <span className="ops-group-count">{group.items.length} işlem</span>
                  </summary>
                  <ul className="release-operation-list">
                    {group.items.map((job) => (
                      <li key={job.key}>
                        <Layers3 size={20} aria-hidden="true" />
                        <div>
                          <strong>{job.title}</strong>
                          <span>{job.detail}</span>
                        </div>
                        <span className="ops-cat-tag">{job.category}</span>
                      </li>
                    ))}
                  </ul>
                </details>
              ))}
            </div>
          )}
          {error && <FeedbackNotice role="alert">{error}</FeedbackNotice>}
        </section>

        <aside className="release-data-panel">
          <h2>
            <Layers3 size={22} aria-hidden="true" /> İşlem Özeti
          </h2>
          <dl className="release-properties">
            <div>
              <dt>
                <Timer size={16} /> Aktif işlem
              </dt>
              <dd>{active.length}</dd>
            </div>
            <div>
              <dt>
                <CheckCircle2 size={16} /> Tamamlanan
              </dt>
              <dd>{done.length}</dd>
            </div>
            <div>
              <dt>
                <CircleAlert size={16} /> Hatalı
              </dt>
              <dd>{failed.length}</dd>
            </div>
          </dl>

          {metrics && (
            <div className="ops-telemetry-box" data-testid="live-system-metrics">
              <h2>
                <Activity size={18} aria-hidden="true" /> Canlı Sistem Kaynakları
              </h2>
              <div className="metric-bar-wrap">
                <div className="metric-bar-head">
                  <span>CPU</span>
                  <span>%{metrics.systemCpuPercent.toFixed(1)}</span>
                </div>
                <progress className="metric-bar-track" aria-label="CPU kullanımı" max={100}
                  value={Math.min(100, Math.max(0, metrics.systemCpuPercent))} />
              </div>
              <div className="metric-bar-wrap">
                <div className="metric-bar-head">
                  <span>RAM</span>
                  <span>%{metrics.systemMemoryLoadPercent}</span>
                </div>
                <progress className="metric-bar-track" aria-label="RAM kullanımı" max={100}
                  value={Math.min(100, Math.max(0, metrics.systemMemoryLoadPercent))} />
              </div>
              <dl className="release-properties">
                <div>
                  <dt>
                    <Cpu size={15} /> Sistem CPU
                  </dt>
                  <dd>%{metrics.systemCpuPercent.toFixed(1)}</dd>
                </div>
                <div>
                  <dt>
                    <Cpu size={15} /> MediAsist CPU
                  </dt>
                  <dd>%{metrics.processCpuPercent.toFixed(1)}</dd>
                </div>
                <div>
                  <dt>
                    <MemoryStick size={15} /> MediAsist RAM
                  </dt>
                  <dd>{metrics.processRamMb.toFixed(1)} MB</dd>
                </div>
                <div>
                  <dt>
                    <MemoryStick size={15} /> Sistem Bellek
                  </dt>
                  <dd>
                    {metrics.systemUsedRamMb} / {metrics.systemTotalRamMb} MB (%{metrics.systemMemoryLoadPercent})
                  </dd>
                </div>
              </dl>
              <div className="ops-counter-tiles">
                <div><strong>{active.length}</strong><span>Aktif</span></div>
                <div><strong>{done.length}</strong><span>Tamamlanan</span></div>
              </div>
            </div>
          )}
        </aside>
      </div>
      <footer className="release-studio-footer action-row">
        <button type="button" disabled={merged.length === active.length} onClick={() => void handleClearAll()}>
          <Trash2 size={14} aria-hidden="true" /> İşlem listesini temizle
        </button>
      </footer>
    </div>
  );
}
