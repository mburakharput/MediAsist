import ArchiveSectionBody from "./ArchiveSectionBody";
import { FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useState } from "react";
import { FolderOpen, Image as ImageIcon, RotateCcw, Search, X } from "lucide-react";
import NativeDrop from "./NativeDrop";
import {
  applyPosterFolderIcon,
  fetchCandidatePosterPreview,
  fetchTmdbPosterPreview,
  restorePosterFolderIcon,
  searchSeriesPoster,
  searchTmdbPosters,
  selectDroppedPosterFolder,
  selectPosterTargetFolder,
  suggestLastPosterFolder,
  type PosterTargetFolderDto,
  type TmdbPosterItemDto,
  type YearLookupCandidateDto,
} from "./services/native";

interface PosterItem extends TmdbPosterItemDto {
  provider: "tvmaze" | "tmdb";
  posterUrl?: string | null;
  detail?: string;
  candidate?: YearLookupCandidateDto;
}

interface Props {
  active?: boolean;
  onClose?: () => void;
  unified?: boolean;
}

function errorMessage(error: unknown, fallback: string): string {
  if (typeof error === "object" && error !== null && "message" in error) {
    return String(error.message);
  }
  return fallback;
}

async function renderPosterDataUrlTo256Png(dataUrl: string): Promise<number[]> {
  const img = await new Promise<HTMLImageElement>((resolve, reject) => {
    const el = new Image();
    el.onload = () => resolve(el);
    el.onerror = () => reject(new Error("Poster görüntüsü işlenemedi."));
    el.src = dataUrl;
  });
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Tuval bağlamı oluşturulamadı.");
  ctx.clearRect(0, 0, 256, 256);
  const scale = Math.min(256 / Math.max(1, img.naturalWidth), 256 / Math.max(1, img.naturalHeight));
  const w = Math.round(img.naturalWidth * scale);
  const h = Math.round(img.naturalHeight * scale);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, Math.floor((256 - w) / 2), Math.floor((256 - h) / 2), w, h);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("PNG simge verisi oluşturulamadı.");
  const buf = await blob.arrayBuffer();
  return Array.from(new Uint8Array(buf));
}

export default function PosterIconPanel({ active = true, onClose, unified }: Props) {
  const [folder, setFolder] = useState<PosterTargetFolderDto>();
  const [kind, setKind] = useState<"Dizi" | "Film">("Dizi");
  const [query, setQuery] = useState("");
  const [year, setYear] = useState("");
  const [results, setResults] = useState<PosterItem[]>([]);
  const [selected, setSelected] = useState<PosterItem>();
  const [previewUrl, setPreviewUrl] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [isError, setIsError] = useState(false);

  useEffect(() => {
    if (!active || folder) return;
    void suggestLastPosterFolder()
      .then((suggested) => {
        if (!suggested) return;
        setFolder(suggested);
        setQuery((prev) => prev || suggested.inferredQuery);
        setYear((prev) => prev || suggested.inferredYear);
        setStatus(
          suggested.hasIcon
            ? `Son çalışılan klasör önerildi: ${suggested.name} (MediAsist simgesi mevcut)`
            : `Son çalışılan klasör önerildi: ${suggested.name}`,
        );
      })
      .catch(() => {
        // Optional convenience suggestion
      });
  }, [active, folder]);

  async function pickDroppedFolder(dropId: number) {
    setBusy(true);
    setStatus("Bırakılan klasör okunuyor…");
    setIsError(false);
    try {
      const target = await selectDroppedPosterFolder(dropId);
      setFolder(target);
      setQuery(target.inferredQuery);
      setYear(target.inferredYear);
      setStatus(
        target.hasIcon
          ? `Seçili klasör: ${target.name} (MediAsist simgesi mevcut)`
          : `Seçili klasör: ${target.name}`,
      );
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, "Bırakılan klasör okunamadı."));
    } finally {
      setBusy(false);
    }
  }

  async function pickFolder() {
    setBusy(true);
    setStatus("Klasör seçiliyor…");
    setIsError(false);
    try {
      const target = await selectPosterTargetFolder();
      setFolder(target);
      setQuery(target.inferredQuery);
      setYear(target.inferredYear);
      setStatus(
        target.hasIcon
          ? `Seçili klasör: ${target.name} (MediAsist simgesi mevcut)`
          : `Seçili klasör: ${target.name}`,
      );
    } catch (error) {
      if (typeof error === "object" && error !== null && "code" in error && error.code === "cancelled") {
        return;
      }
      setIsError(true);
      setStatus(errorMessage(error, "Klasör seçilemedi."));
    } finally {
      setBusy(false);
    }
  }

  async function search() {
    if (!query.trim() || busy) return;
    setBusy(true);
    setStatus("Poster aranıyor…");
    setIsError(false);
    setResults([]);
    setSelected(undefined);
    setPreviewUrl("");
    try {
      let items: PosterItem[];
      if (kind === "Dizi") {
        const match = await searchSeriesPoster(query.trim(), year.trim());
        if (match.candidates?.length) {
          items = match.candidates.filter(({ source }) => source === "tvmaze" || source === "tmdb").map((candidate) => ({
            id: candidate.id, title: candidate.title, year: candidate.year,
            provider: candidate.source === "tvmaze" ? "tvmaze" : "tmdb", posterUrl: candidate.posterUrl,
            detail: candidate.detail, overview: "", candidate,
          }));
        } else if (match.providerId && (match.provider === "tvmaze" || match.provider === "tmdb")) {
          items = [{
            id: match.providerId, title: match.matchedTitle, year: match.seriesFirstYear,
            provider: match.provider, posterUrl: match.posterUrl,
            detail: match.detail, overview: match.overview ?? "",
          }];
        } else {
          items = [];
        }
      } else {
        items = (await searchTmdbPosters(query.trim(), kind, year.trim()))
          .map((item) => ({ ...item, provider: "tmdb" }));
      }
      setResults(items);
      if (items.length === 0) {
        setStatus("Eşleşen yapım bulunamadı.");
      } else if (items.length === 1 && !items[0].candidate) {
        await loadPoster(items[0]);
      } else {
        setStatus(`${items.length} sonuç bulundu. Posteri görmek için doğru yapımı seçin.`);
      }
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, "Poster araması tamamlanamadı."));
    } finally {
      setBusy(false);
    }
  }

  async function loadPoster(item: PosterItem) {
    setSelected(item);
    if (!item.posterUrl && !item.posterPath) {
      setStatus("Bu yapım için poster bulunamadı.");
      return;
    }
    setStatus("Poster önizlemesi indiriliyor…");
    const dataUrl = item.posterUrl
      ? await fetchCandidatePosterPreview(item.posterUrl)
      : await fetchTmdbPosterPreview(item.posterPath!);
    setPreviewUrl(dataUrl);
    setStatus(`Poster hazır: ${item.title}${item.year ? ` (${item.year})` : ""}`);
  }

  async function selectItem(item: PosterItem) {
    setPreviewUrl("");
    setIsError(false);
    setBusy(true);
    try {
      if (!item.candidate) {
        await loadPoster(item);
        return;
      }
      setSelected(item);
      setStatus("Yapım bilgileri alınıyor…");
      const match = await searchSeriesPoster(query.trim(), year.trim(), item.candidate);
      await loadPoster({
        ...item,
        title: match.matchedTitle,
        year: match.seriesFirstYear,
        posterUrl: match.posterUrl ?? item.posterUrl,
        detail: match.detail ?? item.detail,
        overview: match.overview ?? "",
      });
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, "Poster indirilemedi."));
    } finally {
      setBusy(false);
    }
  }

  async function applyIcon() {
    if (!folder || !selected || !previewUrl) return;
    setBusy(true);
    setIsError(false);
    setStatus("Klasör simgesi oluşturuluyor…");
    try {
      const pngBytes = await renderPosterDataUrlTo256Png(previewUrl);
      await applyPosterFolderIcon(pngBytes, selected.id, selected.title, selected.provider);
      setFolder({ ...folder, hasIcon: true });
      setStatus("Klasör simgesi uygulandı. Gezgin'de görünmesi için klasörü yenileyebilirsiniz.");
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, "Klasör simgesi uygulanamadı."));
    } finally {
      setBusy(false);
    }
  }

  async function restoreIcon() {
    if (!folder) return;
    setBusy(true);
    setIsError(false);
    setStatus("Önceki klasör simgesi geri yükleniyor…");
    try {
      await restorePosterFolderIcon();
      setFolder({ ...folder, hasIcon: false });
      setStatus("Önceki klasör simgesi geri yüklendi.");
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, "Simge geri alınamadı."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={`poster-icon-panel${unified ? " archive-section-panel" : ""}`} aria-label="Posterli klasör simgeleri">
      {unified ? (
        <div className="archive-unified-topbar archive-action-bar">
          <div className="archive-topbar-left archive-action-group">
            <button className="release-primary" type="button" onClick={() => void pickFolder()} disabled={busy}>
              <FolderOpen size={14} aria-hidden="true" /> {folder ? `Klasör: ${folder.name}` : "Klasör seç"}
            </button>
            {folder?.hasIcon && (
              <button type="button" onClick={() => void restoreIcon()} disabled={busy}>
                <RotateCcw size={13} aria-hidden="true" /> Simgeyi geri al
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="poster-icon-header">
          <div>
            <h3><ImageIcon size={16} /> Poster / Klasör Simgesi</h3>
            <p className="poster-icon-hint">
              Posteri, geri alınabilir bir klasör simgesi olarak uygulayın.
            </p>
          </div>
          {onClose && (
            <button type="button" onClick={onClose} disabled={busy} aria-label="Poster panelini kapat">
              <X size={15} /> Kapat
            </button>
          )}
        </div>
      )}

      <ArchiveSectionBody unified={unified}>
        {active && (
          <NativeDrop
            hint="Poster simgesi uygulanacak klasörü bırakın."
            action="Klasörü seç"
            disabled={busy}
            hidden={Boolean(folder)}
            onChoose={(drop) => void pickDroppedFolder(drop.id)}
          />
        )}

        <div className="action-row poster-icon-bar">
          {!unified && (
            <button type="button" onClick={() => void pickFolder()} disabled={busy}>
              <FolderOpen size={15} /> {folder ? `Klasör: ${folder.name}` : "Klasör seç"}
            </button>
          )}
          <select
            aria-label="Yapım türü"
            value={kind}
            onChange={(e) => setKind(e.target.value as "Dizi" | "Film")}
            disabled={busy}
          >
            <option value="Dizi">Dizi</option>
            <option value="Film">Film</option>
          </select>
          <input
            type="text"
            aria-label="Dizi veya film adı"
            placeholder="Dizi veya film adı"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void search();
            }}
            disabled={busy}
          />
          <input
            type="text"
            aria-label="Yıl"
            className="poster-year-input"
            placeholder="Yıl"
            maxLength={4}
            value={year}
            onChange={(e) => setYear(e.target.value)}
            disabled={busy}
          />
          <button className="release-primary" type="button" onClick={() => void search()} disabled={busy || !query.trim()}>
            <Search size={15} /> Posteri bul
          </button>
        </div>

        {status && (
          <FeedbackNotice role="status" tone={isError ? "error" : busy ? "progress" : undefined} className={isError ? "status-error-banner" : "poster-icon-status"}>
            {status}
          </FeedbackNotice>
        )}

        {(results.length > 0 || previewUrl) && (
          <div className="poster-icon-body">
            <div className="poster-results-list" role="listbox" aria-label="Poster sonuçları">
              {results.map((item) => {
                const current = selected?.id === item.id && selected.provider === item.provider ? selected : undefined;
                const display = current ?? item;
                return (
                  <button
                    key={`${item.provider}:${item.id}`}
                    type="button"
                    className={current ? "poster-result-row is-selected" : "poster-result-row"}
                    onClick={() => void selectItem(item)}
                    disabled={busy}
                  >
                    <strong>{display.title}{display.year ? ` (${display.year})` : ""}</strong>
                    <span>{display.provider === "tvmaze" ? "TVmaze" : "TMDB"}{display.detail ? ` · ${display.detail}` : ""}</span>
                    {current?.overview && <span className="poster-result-overview">{current.overview}</span>}
                  </button>
                );
              })}
            </div>
            <div className="poster-preview-box">
              {previewUrl ? (
                <img src={previewUrl} alt={selected?.title ?? "Poster önizlemesi"} className="poster-preview-img" />
              ) : (
                <span className="poster-preview-empty">Poster önizlemesi için bir sonuç seçin.</span>
              )}
            </div>
          </div>
        )}

        <div className={`action-row poster-icon-actions${unified ? " archive-section-footer" : ""}`}>
          <button
            type="button"
            onClick={() => void restoreIcon()}
            disabled={busy || !folder || !folder.hasIcon}
          >
            <RotateCcw size={15} /> Bu klasörün simgesini geri al
          </button>
          <button
            className="release-primary"
            type="button"
            onClick={() => void applyIcon()}
            disabled={busy || !folder || !selected || !previewUrl}
          >
            Posteri klasör simgesi yap
          </button>
        </div>
      </ArchiveSectionBody>
    </section>
  );
}
