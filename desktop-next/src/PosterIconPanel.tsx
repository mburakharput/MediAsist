import ArchiveSectionBody from "./ArchiveSectionBody";
import { FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  Folder,
  FolderOpen,
  FolderPlus,
  Image as ImageIcon,
  Languages,
  Moon,
  RotateCcw,
  Search,
  Sparkles,
  Sun,
  Upload,
  X,
} from "lucide-react";
import NativeDrop from "./NativeDrop";
import {
  applyPosterFolderIcon,
  enrichPosterMetadata,
  fetchCandidatePosterPreview,
  fetchTmdbPosterGallery,
  fetchTmdbPosterPreview,
  openProductionPage,
  restorePosterFolderIcon,
  searchSeriesPoster,
  searchTmdbPosters,
  selectDroppedPosterFolder,
  selectPosterTargetFolder,
  suggestLastPosterFolder,
  type PosterTargetFolderDto,
  type TmdbPosterGalleryItemDto,
  type TmdbPosterItemDto,
  type YearLookupCandidateDto,
} from "./services/native";

type IconStyle = "poster" | "folder" | "case";
type FolderColor = "gold" | "slate" | "teal" | "auto";
type PosterProductionKind = "Dizi" | "Mini Dizi" | "Belgesel" | "Animasyon" | "Film";

interface PosterItem extends TmdbPosterItemDto {
  provider: "tvmaze" | "tmdb" | "imdb" | "custom";
  posterUrl?: string | null;
  detail?: string;
  imdbId?: string | null;
  imdbRating?: string | null;
  imdbVotes?: string | null;
  translatedOverview?: string | null;
  detectedKind?: PosterProductionKind;
  candidate?: YearLookupCandidateDto;
}

interface PosterEntry {
  key: string;
  folder?: PosterTargetFolderDto;
  autoSuggested?: boolean;
  kind: PosterProductionKind;
  query: string;
  year: string;
  results: PosterItem[];
  selected?: PosterItem;
  previewUrl: string;
  iconStyle: IconStyle;
  folderColor: FolderColor;
  seasonBadge: string;
  showSeasonBadge: boolean;
  gallery: TmdbPosterGalleryItemDto[];
  activeGalleryPath?: string;
}

function detectSeasonBadge(name?: string): string {
  if (!name) return "";
  const sMatch = name.match(/\bS(\d{1,2})\b/i) ?? name.match(/\bSezon\s*(\d{1,2})\b/i);
  if (!sMatch) return "";
  return `S${sMatch[1].padStart(2, "0")}`;
}

const GENERIC_FOLDER_NAMES = new Set([
  "desktop",
  "masaüstü",
  "downloads",
  "indirilenler",
  "documents",
  "belgeler",
  "videos",
  "videolar",
  "pictures",
  "resimler",
  "music",
  "müzik",
  "users",
  "kullanıcılar",
]);

interface Props {
  active?: boolean;
  onClose?: () => void;
  unified?: boolean;
}

const GENRE_TR: Record<string, string> = {
  drama: "Dram",
  thriller: "Gerilim",
  mystery: "Gizem",
  supernatural: "Doğaüstü",
  comedy: "Komedi",
  crime: "Suç",
  action: "Aksiyon",
  "science-fiction": "Bilim Kurgu",
  "sci-fi": "Bilim Kurgu",
  horror: "Korku",
  documentary: "Belgesel",
  animation: "Animasyon",
  anime: "Anime",
  adventure: "Macera",
  fantasy: "Fantastik",
  romance: "Romantik",
  family: "Aile",
  history: "Tarih",
  war: "Savaş",
  music: "Müzik",
  western: "Vahşi Batı",
  legal: "Hukuk",
  medical: "Tıp",
  espionage: "Casusluk",
  sports: "Spor",
  children: "Çocuk",
  nature: "Doğa",
  travel: "Gezi",
  food: "Yemek",
};

function translateDetailToTr(detail?: string): string {
  if (!detail) return "";
  return detail
    .split(" · ")
    .map((segment) =>
      segment
        .split(", ")
        .map((part) => GENRE_TR[part.trim().toLowerCase()] ?? part)
        .join(", "),
    )
    .join(" · ");
}

function errorMessage(error: unknown, fallback: string): string {
  if (typeof error === "object" && error !== null && "message" in error) {
    return String(error.message);
  }
  return fallback;
}

function folderEntryKey(folder: PosterTargetFolderDto): string {
  return folder.id !== undefined ? `folder:${folder.id}` : `name:${folder.name}`;
}

function createEmptyEntry(key = "scratch"): PosterEntry {
  return {
    key,
    kind: "Dizi",
    query: "",
    year: "",
    results: [],
    previewUrl: "",
    iconStyle: "folder",
    folderColor: "gold",
    seasonBadge: "",
    showSeasonBadge: false,
    gallery: [],
  };
}

function drawRoundedRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
) {
  const rad = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rad, y);
  ctx.arcTo(x + w, y, x + w, y + h, rad);
  ctx.arcTo(x + w, y + h, x, y + h, rad);
  ctx.arcTo(x, y + h, x, y, rad);
  ctx.arcTo(x, y, x + w, y, rad);
  ctx.closePath();
}

function sampleDominantFolderColors(img: HTMLImageElement): [string, string] {
  try {
    const sample = document.createElement("canvas");
    sample.width = 16;
    sample.height = 16;
    const sctx = sample.getContext("2d");
    if (!sctx) return ["#f5c24c", "#d9921c"];
    sctx.drawImage(img, 0, 0, 16, 16);
    const data = sctx.getImageData(0, 0, 16, 16).data;
    let r = 0;
    let g = 0;
    let b = 0;
    let n = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] < 128) continue;
      r += data[i];
      g += data[i + 1];
      b += data[i + 2];
      n++;
    }
    if (n === 0) return ["#f5c24c", "#d9921c"];
    const ar = Math.min(230, Math.max(40, Math.round(r / n)));
    const ag = Math.min(230, Math.max(40, Math.round(g / n)));
    const ab = Math.min(230, Math.max(40, Math.round(b / n)));
    const top = `rgb(${Math.min(255, ar + 26)}, ${Math.min(255, ag + 26)}, ${Math.min(255, ab + 26)})`;
    const bot = `rgb(${Math.max(15, ar - 32)}, ${Math.max(15, ag - 32)}, ${Math.max(15, ab - 32)})`;
    return [top, bot];
  } catch {
    return ["#f5c24c", "#d9921c"];
  }
}

function drawSeasonBadgeOverlay(ctx: CanvasRenderingContext2D, badge: string) {
  const clean = badge.trim().toUpperCase().slice(0, 6);
  if (!clean) return;
  ctx.save();
  ctx.font = "800 34px 'Segoe UI', system-ui, sans-serif";
  const textW = ctx.measureText(clean).width;
  const padX = 14;
  const boxW = Math.max(66, Math.round(textW + padX * 2));
  const boxH = 44;
  const bx = 240 - boxW;
  const by = 240 - boxH;
  ctx.shadowColor = "rgba(0, 0, 0, 0.5)";
  ctx.shadowBlur = 10;
  ctx.shadowOffsetY = 3;
  drawRoundedRect(ctx, bx, by, boxW, boxH, 10);
  ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
  ctx.fill();
  ctx.restore();

  ctx.save();
  drawRoundedRect(ctx, bx, by, boxW, boxH, 10);
  ctx.strokeStyle = "rgba(45, 212, 191, 0.9)";
  ctx.lineWidth = 2.5;
  ctx.stroke();
  ctx.font = "800 30px 'Segoe UI', system-ui, sans-serif";
  ctx.fillStyle = "#f8fafc";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(clean, bx + boxW / 2, by + boxH / 2 + 1);
  ctx.restore();
}

async function drawStyledIconCanvas(
  dataUrl: string,
  style: IconStyle,
  options?: { folderColor?: FolderColor; seasonBadge?: string },
): Promise<HTMLCanvasElement> {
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
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";

  const drawCover = (dx: number, dy: number, dw: number, dh: number, radius: number) => {
    const srcRatio = Math.max(1, img.naturalWidth) / Math.max(1, img.naturalHeight);
    const dstRatio = dw / dh;
    let sx = 0;
    let sy = 0;
    let sw = img.naturalWidth;
    let sh = img.naturalHeight;
    if (srcRatio > dstRatio) {
      sw = Math.round(img.naturalHeight * dstRatio);
      sx = Math.floor((img.naturalWidth - sw) / 2);
    } else {
      sh = Math.round(img.naturalWidth / dstRatio);
      sy = Math.floor((img.naturalHeight - sh) / 2);
    }
    ctx.save();
    drawRoundedRect(ctx, dx, dy, dw, dh, radius);
    ctx.clip();
    ctx.drawImage(img, sx, sy, sw, sh, dx, dy, dw, dh);
    ctx.restore();
  };

  if (style === "folder") {
    ctx.save();
    ctx.shadowColor = "rgba(15, 23, 42, 0.35)";
    ctx.shadowBlur = 14;
    ctx.shadowOffsetY = 6;
    const backGrad = ctx.createLinearGradient(0, 24, 0, 240);
    const fc = options?.folderColor ?? "gold";
    const [topColor, botColor] =
      fc === "slate"
        ? ["#475569", "#1e293b"]
        : fc === "teal"
          ? ["#14b8a6", "#0f766e"]
          : fc === "auto"
            ? sampleDominantFolderColors(img)
            : ["#f5c24c", "#d9921c"];
    backGrad.addColorStop(0, topColor);
    backGrad.addColorStop(1, botColor);
    ctx.fillStyle = backGrad;
    ctx.beginPath();
    ctx.moveTo(22, 40);
    ctx.arcTo(22, 26, 38, 26, 12);
    ctx.lineTo(100, 26);
    ctx.lineTo(118, 44);
    ctx.lineTo(220, 44);
    ctx.arcTo(234, 44, 234, 58, 12);
    ctx.lineTo(234, 224);
    ctx.arcTo(234, 238, 220, 238, 12);
    ctx.lineTo(36, 238);
    ctx.arcTo(22, 238, 22, 224, 12);
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    drawCover(30, 56, 196, 174, 10);
    ctx.save();
    drawRoundedRect(ctx, 30, 56, 196, 174, 10);
    ctx.strokeStyle = "rgba(255, 255, 255, 0.45)";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.restore();
    if (options?.seasonBadge) drawSeasonBadgeOverlay(ctx, options.seasonBadge);
    return canvas;
  }

  if (style === "case") {
    const caseX = 34;
    const caseY = 10;
    const caseW = 188;
    const caseH = 236;
    ctx.save();
    ctx.shadowColor = "rgba(15, 23, 42, 0.45)";
    ctx.shadowBlur = 16;
    ctx.shadowOffsetY = 6;
    drawRoundedRect(ctx, caseX, caseY, caseW, caseH, 12);
    const caseGrad = ctx.createLinearGradient(caseX, caseY, caseX + caseW, caseY);
    caseGrad.addColorStop(0, "#0f172a");
    caseGrad.addColorStop(0.12, "#1e293b");
    caseGrad.addColorStop(1, "#0f172a");
    ctx.fillStyle = caseGrad;
    ctx.fill();
    ctx.restore();

    ctx.save();
    drawRoundedRect(ctx, caseX + 14, caseY + 5, caseW - 22, 12, 4);
    const gloss = ctx.createLinearGradient(0, caseY + 5, 0, caseY + 17);
    gloss.addColorStop(0, "rgba(56, 189, 248, 0.45)");
    gloss.addColorStop(1, "rgba(15, 23, 42, 0.1)");
    ctx.fillStyle = gloss;
    ctx.fill();
    ctx.restore();

    drawCover(caseX + 18, caseY + 22, caseW - 26, caseH - 30, 6);

    ctx.save();
    ctx.fillStyle = "rgba(255, 255, 255, 0.14)";
    ctx.fillRect(caseX + 13, caseY + 18, 2, caseH - 26);
    drawRoundedRect(ctx, caseX, caseY, caseW, caseH, 12);
    ctx.strokeStyle = "rgba(255, 255, 255, 0.22)";
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.restore();
    if (options?.seasonBadge) drawSeasonBadgeOverlay(ctx, options.seasonBadge);
    return canvas;
  }

  const scale = Math.min(236 / Math.max(1, img.naturalWidth), 236 / Math.max(1, img.naturalHeight));
  const w = Math.round(img.naturalWidth * scale);
  const h = Math.round(img.naturalHeight * scale);
  const x = Math.floor((256 - w) / 2);
  const y = Math.floor((256 - h) / 2);

  ctx.save();
  ctx.shadowColor = "rgba(15, 23, 42, 0.38)";
  ctx.shadowBlur = 14;
  ctx.shadowOffsetY = 5;
  drawRoundedRect(ctx, x, y, w, h, 14);
  ctx.fillStyle = "#0f172a";
  ctx.fill();
  ctx.restore();

  ctx.save();
  drawRoundedRect(ctx, x, y, w, h, 14);
  ctx.clip();
  ctx.drawImage(img, x, y, w, h);
  ctx.restore();

  ctx.save();
  drawRoundedRect(ctx, x, y, w, h, 14);
  ctx.strokeStyle = "rgba(255, 255, 255, 0.28)";
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.restore();
  if (options?.seasonBadge) drawSeasonBadgeOverlay(ctx, options.seasonBadge);
  return canvas;
}

async function renderPosterDataUrlTo256Png(
  dataUrl: string,
  style: IconStyle,
  options?: { folderColor?: FolderColor; seasonBadge?: string },
): Promise<number[]> {
  const canvas = await drawStyledIconCanvas(dataUrl, style, options);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("PNG simge verisi oluşturulamadı.");
  const buf = await blob.arrayBuffer();
  return Array.from(new Uint8Array(buf));
}

export default function PosterIconPanel({ active = true, onClose, unified }: Props) {
  const [entries, setEntries] = useState<PosterEntry[]>([createEmptyEntry()]);
  const [activeKey, setActiveKey] = useState<string>("scratch");
  const [selectAllMode, setSelectAllMode] = useState(false);
  const [styledPreviewUrl, setStyledPreviewUrl] = useState<string>("");
  const [stylePreviews, setStylePreviews] = useState<Record<IconStyle, string>>({
    folder: "",
    poster: "",
    case: "",
  });
  const [galleryLoading, setGalleryLoading] = useState(false);
  const [studioSubTab, setStudioSubTab] = useState<"gallery" | "styles" | "queue">("gallery");
  const [queryMenuOpen, setQueryMenuOpen] = useState(false);
  const [stageBg, setStageBg] = useState<"light" | "dark">("light");
  const [showOriginalOverview, setShowOriginalOverview] = useState(false);
  const [enriching, setEnriching] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [isError, setIsError] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const queryComboRef = useRef<HTMLDivElement>(null);
  const enrichSeqRef = useRef(0);
  const suggestedOnceRef = useRef(false);

  const currentEntry = entries.find((e) => e.key === activeKey) ?? entries[0];
  const folder = currentEntry.folder;
  const kind = currentEntry.kind;
  const query = currentEntry.query;
  const year = currentEntry.year;
  const results = currentEntry.results;
  const selected = currentEntry.selected;
  const previewUrl = currentEntry.previewUrl;
  const iconStyle = currentEntry.iconStyle;
  const folderColor = currentEntry.folderColor;
  const seasonBadge = currentEntry.seasonBadge;
  const showSeasonBadge = currentEntry.showSeasonBadge;
  const gallery = currentEntry.gallery;
  const activeGalleryPath = currentEntry.activeGalleryPath;

  function patchEntry(targetKey: string, updater: (entry: PosterEntry) => PosterEntry) {
    setEntries((prev) => prev.map((e) => (e.key === targetKey ? updater(e) : e)));
  }

  function updateCurrent(updater: (entry: PosterEntry) => PosterEntry) {
    patchEntry(currentEntry.key, updater);
  }

  useEffect(() => {
    if (!queryMenuOpen) return;
    const onDown = (event: MouseEvent) => {
      if (queryComboRef.current && !queryComboRef.current.contains(event.target as Node)) {
        setQueryMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [queryMenuOpen]);

  useEffect(() => {
    const onNamingCleared = () => {
      suggestedOnceRef.current = true;
      setEntries((prev) => (prev.some((e) => e.autoSuggested) ? [createEmptyEntry()] : prev));
      setActiveKey((prev) => {
        const current = entries.find((e) => e.key === prev);
        return current?.autoSuggested ? "scratch" : prev;
      });
      setSelectAllMode(false);
      setStyledPreviewUrl("");
      setStatus("");
      setIsError(false);
    };
    window.addEventListener("mediasist-naming-cleared", onNamingCleared);
    return () => window.removeEventListener("mediasist-naming-cleared", onNamingCleared);
  }, [entries]);

  useEffect(() => {
    if (!active || suggestedOnceRef.current) return;
    if (entries.some((e) => e.folder)) return;
    suggestedOnceRef.current = true;
    void suggestLastPosterFolder()
      .then((suggested) => {
        if (!suggested) return;
        if (GENERIC_FOLDER_NAMES.has(suggested.name.trim().toLowerCase())) return;
        const key = folderEntryKey(suggested);
        const autoBadge = detectSeasonBadge(suggested.name);
        setEntries([
          {
            key,
            folder: suggested,
            autoSuggested: true,
            kind: suggested.inferredKind ?? "Dizi",
            query: suggested.inferredQuery,
            year: suggested.inferredYear,
            results: [],
            previewUrl: "",
            iconStyle: "folder",
            folderColor: "gold",
            seasonBadge: autoBadge,
            showSeasonBadge: Boolean(autoBadge),
            gallery: [],
          },
        ]);
        setActiveKey(key);
        setStatus(
          suggested.hasIcon
            ? `Son çalışılan klasör önerildi: ${suggested.name} (MediAsist simgesi mevcut)`
            : `Son çalışılan klasör önerildi: ${suggested.name}`,
        );
      })
      .catch(() => {
        // Optional convenience suggestion
      });
  }, [active, entries]);

  useEffect(() => {
    if (!previewUrl) {
      setStyledPreviewUrl("");
      setStylePreviews({ folder: "", poster: "", case: "" });
      return;
    }
    let cancelled = false;
    const opts = {
      folderColor,
      seasonBadge: showSeasonBadge ? seasonBadge : "",
    };
    void Promise.all([
      drawStyledIconCanvas(previewUrl, "folder", opts).then((c) => c.toDataURL("image/png")),
      drawStyledIconCanvas(previewUrl, "poster", opts).then((c) => c.toDataURL("image/png")),
      drawStyledIconCanvas(previewUrl, "case", opts).then((c) => c.toDataURL("image/png")),
    ])
      .then(([folderImg, posterImg, caseImg]) => {
        if (cancelled) return;
        const next: Record<IconStyle, string> = {
          folder: folderImg,
          poster: posterImg,
          case: caseImg,
        };
        setStylePreviews(next);
        setStyledPreviewUrl(next[iconStyle]);
      })
      .catch(() => {
        if (!cancelled) {
          setStyledPreviewUrl(previewUrl);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [previewUrl, iconStyle, folderColor, showSeasonBadge, seasonBadge]);

  function triggerEnrichment(entryKey: string, item: PosterItem, entryKind: PosterProductionKind) {
    if (item.provider === "custom") return;
    const seq = ++enrichSeqRef.current;
    setEnriching(true);
    setShowOriginalOverview(false);
    void enrichPosterMetadata({
      overview: item.overview,
      imdbId: item.imdbId,
      provider: item.provider,
      providerId: item.id,
      kind: entryKind === "Film" ? "Film" : "Dizi",
    })
      .then((enriched) => {
        if (enrichSeqRef.current !== seq) return;
        const patchItem = (entry: PosterItem): PosterItem =>
          entry.id === item.id && entry.provider === item.provider
            ? {
                ...entry,
                imdbId: enriched.imdbId ?? entry.imdbId,
                imdbRating: enriched.imdbRating ?? entry.imdbRating,
                imdbVotes: enriched.imdbVotes ?? entry.imdbVotes,
                translatedOverview: enriched.translatedOverview ?? entry.translatedOverview,
              }
            : entry;
        patchEntry(entryKey, (cur) => ({
          ...cur,
          selected: cur.selected ? patchItem(cur.selected) : cur.selected,
          results: cur.results.map(patchItem),
        }));
      })
      .catch(() => {
        // Best-effort non-blocking enrichment
      })
      .finally(() => {
        if (enrichSeqRef.current === seq) setEnriching(false);
      });
  }

  async function loadPosterForEntry(entryKey: string, item: PosterItem, entryKind: PosterProductionKind) {
    patchEntry(entryKey, (cur) => ({
      ...cur,
      selected: item,
      kind: item.detectedKind ?? cur.kind,
      gallery: [],
      activeGalleryPath: item.posterPath ?? undefined,
    }));
    triggerEnrichment(entryKey, item, item.detectedKind ?? entryKind);
    if (item.provider === "tmdb" && item.id > 0) {
      setGalleryLoading(true);
      void fetchTmdbPosterGallery(item.id, (item.detectedKind ?? entryKind) === "Film" ? "Film" : "Dizi")
        .then((items) => {
          patchEntry(entryKey, (cur) => ({
            ...cur,
            gallery: items,
          }));
        })
        .catch(() => {
          // Best-effort gallery
        })
        .finally(() => {
          setGalleryLoading(false);
        });
    }
    if (!item.posterUrl && !item.posterPath) {
      setStatus("Bu yapım için poster bulunamadı.");
      return;
    }
    setStatus("Poster önizlemesi indiriliyor…");
    const dataUrl = item.posterUrl
      ? await fetchCandidatePosterPreview(item.posterUrl)
      : await fetchTmdbPosterPreview(item.posterPath!);
    patchEntry(entryKey, (cur) => ({ ...cur, previewUrl: dataUrl }));
    setStatus(`Poster hazır: ${item.title}${item.year ? ` (${item.year})` : ""}`);
  }

  function mapArchiveMatchToItems(
    match: Awaited<ReturnType<typeof searchSeriesPoster>>,
    fallbackKind?: PosterProductionKind,
  ): PosterItem[] {
    if (match.candidates?.length) {
      return match.candidates
        .filter(({ source }) => source === "tvmaze" || source === "tmdb" || source === "tmdbMovie")
        .map((candidate) => ({
          id: candidate.id,
          title: candidate.title,
          year: candidate.year,
          provider: candidate.source === "tvmaze" ? "tvmaze" : "tmdb",
          posterUrl: candidate.posterUrl,
          detail: candidate.detail,
          overview: "",
          detectedKind: match.productionKind ?? fallbackKind,
          candidate,
        }));
    }
    if (match.providerId && match.provider) {
      const prov: PosterItem["provider"] =
        match.provider === "tvmaze"
          ? "tvmaze"
          : match.provider === "imdbMovie" || match.provider === "omdbMovie"
            ? "imdb"
            : "tmdb";
      return [
        {
          id: match.providerId,
          title: match.matchedTitle,
          year: match.seriesFirstYear,
          provider: prov,
          posterUrl: match.posterUrl,
          detail: match.detail,
          imdbId: match.imdbId,
          overview: match.overview ?? "",
          detectedKind: match.productionKind ?? fallbackKind,
        },
      ];
    }
    return [];
  }

  async function searchForEntry(entryKey: string, q: string, y: string, entryKind: PosterProductionKind, autoDetect = false) {
    if (!q.trim()) return;
    setBusy(true);
    setStatus("Poster aranıyor…");
    setIsError(false);
    patchEntry(entryKey, (cur) => ({
      ...cur,
      results: [],
      selected: undefined,
      previewUrl: "",
    }));
    try {
      let items: PosterItem[] = [];
      let resolvedKind: PosterProductionKind = entryKind;
      if (entryKind === "Film") {
        const movieMatch = await searchSeriesPoster(q.trim(), y.trim(), undefined, true).catch(() => undefined);
        if (movieMatch) {
          items = mapArchiveMatchToItems(movieMatch, "Film");
          if (movieMatch.productionKind) resolvedKind = movieMatch.productionKind;
        }
        if (items.length === 0) {
          const tmdbItems = await searchTmdbPosters(q.trim(), "Film", y.trim())
            .then((list) => list.map((item) => ({ ...item, provider: "tmdb" as const, detectedKind: "Film" as const })))
            .catch(() => [] as PosterItem[]);
          if (tmdbItems.length > 0) {
            items = tmdbItems;
          }
        }
        if (items.length === 0 && autoDetect) {
          const seriesMatch = await searchSeriesPoster(q.trim(), y.trim()).catch(() => undefined);
          if (seriesMatch) {
            items = mapArchiveMatchToItems(seriesMatch);
            resolvedKind = seriesMatch.productionKind ?? "Dizi";
          }
        }
      } else {
        const seriesMatch = await searchSeriesPoster(q.trim(), y.trim()).catch(() => undefined);
        if (seriesMatch) {
          items = mapArchiveMatchToItems(seriesMatch);
          if (seriesMatch.productionKind) resolvedKind = seriesMatch.productionKind;
        }
        // If auto-detecting a dropped/added folder and series lookup found nothing, try movie lookup automatically.
        if (items.length === 0 && autoDetect) {
          const movieMatch = await searchSeriesPoster(q.trim(), y.trim(), undefined, true).catch(() => undefined);
          if (movieMatch) {
            items = mapArchiveMatchToItems(movieMatch, "Film");
            resolvedKind = movieMatch.productionKind ?? "Film";
          }
        }
      }
      patchEntry(entryKey, (cur) => ({ ...cur, results: items, kind: resolvedKind }));
      if (items.length === 0) {
        setStatus("Eşleşen yapım bulunamadı.");
      } else if (items.length === 1 && !items[0].candidate) {
        await loadPosterForEntry(entryKey, items[0], resolvedKind);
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

  function addOrActivateFolder(target: PosterTargetFolderDto, autoSearch = true) {
    const key = folderEntryKey(target);
    let alreadyExists = false;
    setEntries((prev) => {
      const existing = prev.find((e) => e.key === key);
      if (existing) {
        alreadyExists = true;
        return prev.map((e) => (e.key === key ? { ...e, folder: target } : e));
      }
      const initialKind: PosterProductionKind = target.inferredKind ?? "Dizi";
      const autoBadge = detectSeasonBadge(target.name);
      const nextEntry: PosterEntry = {
        key,
        folder: target,
        kind: initialKind,
        query: target.inferredQuery,
        year: target.inferredYear,
        results: [],
        previewUrl: "",
        iconStyle: currentEntry.iconStyle,
        folderColor: currentEntry.folderColor,
        seasonBadge: autoBadge,
        showSeasonBadge: Boolean(autoBadge),
        gallery: [],
      };
      // Replace the empty scratch or unused auto-suggested entry
      if (
        prev.length === 1
        && (!prev[0].folder || prev[0].autoSuggested)
        && !prev[0].previewUrl
        && prev[0].results.length === 0
      ) {
        return [nextEntry];
      }
      return [...prev, nextEntry];
    });
    setActiveKey(key);
    setShowOriginalOverview(false);
    setStatus(
      target.hasIcon
        ? `Seçili klasör: ${target.name} (MediAsist simgesi mevcut)`
        : `Seçili klasör: ${target.name}`,
    );
    if (autoSearch && !alreadyExists && target.inferredQuery.trim()) {
      void searchForEntry(key, target.inferredQuery, target.inferredYear, target.inferredKind ?? "Dizi", true);
    }
  }

  async function pickDroppedFolder(dropId: number) {
    setBusy(true);
    setStatus("Bırakılan klasör okunuyor…");
    setIsError(false);
    try {
      const target = await selectDroppedPosterFolder(dropId);
      setBusy(false);
      addOrActivateFolder(target, true);
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, "Bırakılan klasör okunamadı."));
      setBusy(false);
    }
  }

  async function pickFolder() {
    setBusy(true);
    setStatus("Klasör seçiliyor…");
    setIsError(false);
    try {
      const target = await selectPosterTargetFolder();
      setBusy(false);
      addOrActivateFolder(target, true);
    } catch (error) {
      if (typeof error === "object" && error !== null && "code" in error && error.code === "cancelled") {
        setBusy(false);
        return;
      }
      setIsError(true);
      setStatus(errorMessage(error, "Klasör seçilemedi."));
      setBusy(false);
    }
  }

  function clearAllEntries() {
    const scratch = createEmptyEntry();
    setEntries([scratch]);
    setActiveKey(scratch.key);
    setSelectAllMode(false);
    setShowOriginalOverview(false);
    setStatus("");
    setIsError(false);
  }

  function removeEntry(keyToRemove: string) {
    setEntries((prev) => {
      const remaining = prev.filter((e) => e.key !== keyToRemove);
      if (remaining.length === 0) {
        const scratch = createEmptyEntry();
        setActiveKey(scratch.key);
        return [scratch];
      }
      if (activeKey === keyToRemove) {
        setActiveKey(remaining[0].key);
      }
      return remaining;
    });
  }

  function handleCustomImageFile(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = typeof reader.result === "string" ? reader.result : "";
      if (!dataUrl) return;
      const baseName = file.name.replace(/\.[^.]+$/, "");
      const customItem: PosterItem = {
        id: Date.now(),
        title: baseName || "Özel Görsel",
        year: "",
        overview: "",
        provider: "custom",
        detail: "Yerel görsel",
      };
      updateCurrent((cur) => ({
        ...cur,
        selected: customItem,
        previewUrl: dataUrl,
      }));
      setIsError(false);
      setStatus(`Özel görsel yüklendi: ${file.name}`);
    };
    reader.onerror = () => {
      setIsError(true);
      setStatus("Görsel dosyası okunamadı.");
    };
    reader.readAsDataURL(file);
  }

  async function search() {
    if (!query.trim() || busy) return;
    await searchForEntry(currentEntry.key, query, year, kind);
  }

  async function selectItem(item: PosterItem) {
    const targetKey = currentEntry.key;
    const entryKind = currentEntry.kind;
    patchEntry(targetKey, (cur) => ({ ...cur, previewUrl: "" }));
    setIsError(false);
    setBusy(true);
    try {
      if (!item.candidate) {
        await loadPosterForEntry(targetKey, item, entryKind);
        return;
      }
      patchEntry(targetKey, (cur) => ({ ...cur, selected: item }));
      setStatus("Yapım bilgileri alınıyor…");
      const match = await searchSeriesPoster(query.trim(), year.trim(), item.candidate);
      const merged: PosterItem = {
        ...item,
        title: match.matchedTitle,
        year: match.seriesFirstYear,
        posterUrl: match.posterUrl ?? item.posterUrl,
        detail: match.detail ?? item.detail,
        imdbId: match.imdbId ?? item.imdbId,
        overview: match.overview ?? "",
        detectedKind: match.productionKind ?? item.detectedKind,
      };
      patchEntry(targetKey, (cur) => ({
        ...cur,
        results: cur.results.map((entry) =>
          entry.id === item.id && entry.provider === item.provider ? merged : entry,
        ),
      }));
      await loadPosterForEntry(targetKey, merged, entryKind);
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, "Poster indirilemedi."));
    } finally {
      setBusy(false);
    }
  }

  async function selectGalleryPoster(posterPath: string) {
    if (busy || posterPath === activeGalleryPath) return;
    const targetKey = currentEntry.key;
    setBusy(true);
    setIsError(false);
    setStatus("Alternatif poster indiriliyor…");
    try {
      const dataUrl = await fetchTmdbPosterPreview(posterPath);
      patchEntry(targetKey, (cur) => ({
        ...cur,
        previewUrl: dataUrl,
        activeGalleryPath: posterPath,
      }));
      setStatus("Alternatif poster seçildi.");
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, "Alternatif poster indirilemedi."));
    } finally {
      setBusy(false);
    }
  }

  async function applyIcon() {
    if (!folder || !selected || !previewUrl) return;
    const targetKey = currentEntry.key;
    setBusy(true);
    setIsError(false);
    setStatus("Klasör simgesi oluşturuluyor…");
    try {
      const pngBytes = await renderPosterDataUrlTo256Png(previewUrl, iconStyle, {
        folderColor,
        seasonBadge: showSeasonBadge ? seasonBadge : "",
      });
      const providerArg = selected.provider === "imdb" ? "custom" : selected.provider;
      await applyPosterFolderIcon(pngBytes, selected.id, selected.title, providerArg, folder.id);
      patchEntry(targetKey, (cur) => ({
        ...cur,
        folder: cur.folder ? { ...cur.folder, hasIcon: true } : cur.folder,
      }));
      setStatus("Klasör simgesi uygulandı. Gezgin'de görünmesi için klasörü yenileyebilirsiniz.");
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, "Klasör simgesi uygulanamadı."));
    } finally {
      setBusy(false);
    }
  }

  async function applyAllReadyIcons() {
    const ready = entries.filter((e) => e.folder && !e.folder.hasIcon && e.selected && e.previewUrl);
    if (ready.length === 0 || busy) return;
    setBusy(true);
    setIsError(false);
    let done = 0;
    try {
      for (const entry of ready) {
        if (!entry.folder || !entry.selected || !entry.previewUrl) continue;
        setStatus(`Uygulanıyor (${done + 1}/${ready.length}): ${entry.folder.name}…`);
        const pngBytes = await renderPosterDataUrlTo256Png(entry.previewUrl, entry.iconStyle, {
          folderColor: entry.folderColor,
          seasonBadge: entry.showSeasonBadge ? entry.seasonBadge : "",
        });
        const providerArg = entry.selected.provider === "imdb" ? "custom" : entry.selected.provider;
        await applyPosterFolderIcon(
          pngBytes,
          entry.selected.id,
          entry.selected.title,
          providerArg,
          entry.folder.id,
        );
        patchEntry(entry.key, (cur) => ({
          ...cur,
          folder: cur.folder ? { ...cur.folder, hasIcon: true } : cur.folder,
        }));
        done++;
      }
      setSelectAllMode(false);
      setStatus(`${done} klasörün poster simgesi uygulandı.`);
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, `Toplu simge uygulama kesildi (${done}/${ready.length}).`));
    } finally {
      setBusy(false);
    }
  }

  async function restoreIcon() {
    if (!folder) return;
    const targetKey = currentEntry.key;
    setBusy(true);
    setIsError(false);
    setStatus("Önceki klasör simgesi geri yükleniyor…");
    try {
      await restorePosterFolderIcon(folder.id);
      patchEntry(targetKey, (cur) => ({
        ...cur,
        folder: cur.folder ? { ...cur.folder, hasIcon: false } : cur.folder,
      }));
      setStatus("Önceki klasör simgesi geri yüklendi.");
    } catch (error) {
      setIsError(true);
      setStatus(errorMessage(error, "Simge geri alınamadı."));
    } finally {
      setBusy(false);
    }
  }

  const folderEntries = entries.filter((e) => Boolean(e.folder));
  const pendingReadyCount = entries.filter(
    (e) => e.folder && !e.folder.hasIcon && e.selected && e.previewUrl,
  ).length;
  const currentHasIcon = Boolean(folder?.hasIcon);
  const activePreviewImg = styledPreviewUrl || previewUrl;

  return (
    <section
      className={`poster-icon-panel${unified ? " archive-section-panel" : ""}`}
      aria-label="Posterli klasör simgeleri"
    >
      <input
        ref={fileInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        hidden
        onChange={handleCustomImageFile}
      />

      {unified ? (
        <div className="archive-unified-topbar archive-action-bar poster-studio-topbar" style={{ flexWrap: "nowrap", gap: 8 }}>
          <div className="archive-topbar-left archive-action-group" style={{ flexWrap: "nowrap", minWidth: 0, flex: "1 1 auto", overflow: "hidden" }}>
            <button className="release-primary" type="button" onClick={() => void pickFolder()} disabled={busy} style={{ flexShrink: 0 }}>
              {folder ? <FolderPlus size={14} aria-hidden="true" /> : <FolderOpen size={14} aria-hidden="true" />}{" "}
              {folder ? "Klasör ekle" : "Klasör seç"}
            </button>
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={busy || (currentHasIcon && !selectAllMode)}
              style={{ flexShrink: 0 }}
            >
              <Upload size={14} aria-hidden="true" /> Görsel yükle
            </button>
            {folder && (
              <span
                className={`poster-folder-badge${folder.hasIcon ? " has-icon" : ""}`}
                style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                title={`${folder.name} · ${folder.hasIcon ? "Özel simge aktif" : "Varsayılan simge"}`}
              >
                {folder.name} · {folder.hasIcon ? "Özel simge aktif" : "Varsayılan simge"}
              </span>
            )}
          </div>
          <div className="archive-topbar-right archive-action-group" style={{ flexShrink: 0, flexWrap: "nowrap", marginLeft: "auto" }}>
            {folder?.hasIcon && (
              <button type="button" onClick={() => void restoreIcon()} disabled={busy}>
                <RotateCcw size={13} aria-hidden="true" /> Simgeyi geri al
              </button>
            )}
            {folderEntries.length > 0 && (
              <button
                type="button"
                className="poster-queue-clear-btn"
                onClick={clearAllEntries}
                disabled={busy}
                title={folderEntries.length > 1 ? "Listedeki tüm klasörleri kaldır" : "Klasörü listeden kaldır"}
              >
                <X size={13} aria-hidden="true" /> {folderEntries.length > 1 ? "Tümünü kaldır" : "Kaldır"}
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
            hint="Poster simgesi uygulanacak klasörleri sürükleyip bırakın."
            action="Klasörü seç"
            disabled={busy}
            hidden={Boolean(folder)}
            onChoose={(drop) => void pickDroppedFolder(drop.id)}
          />
        )}

        {folderEntries.length > 1 && (
          <div className="poster-queue-bar" role="tablist" aria-label="Yüklü yapım klasörleri">
            <button
              type="button"
              className={`poster-queue-all-btn${selectAllMode ? " is-active" : ""}`}
              aria-pressed={selectAllMode}
              onClick={() => setSelectAllMode((prev) => !prev)}
              disabled={busy}
              title="Tüm klasörlere toplu uygulama modunu aç/kapat"
            >
              <span className={`poster-queue-all-check${selectAllMode ? " is-checked" : ""}`} aria-hidden="true">
                {selectAllMode && <Check size={11} />}
              </span>
              <span>Tümü</span>
            </button>
            <div className="poster-queue-pills">
              {folderEntries.map((entry) => {
                const isCurrent = !selectAllMode && entry.key === currentEntry.key;
                const label = entry.selected?.title || entry.folder?.name || "Klasör";
                return (
                  <div
                    key={entry.key}
                    className={`poster-queue-pill${isCurrent ? " is-active" : ""}${selectAllMode ? " is-all-selected" : ""}`}
                  >
                    <button
                      type="button"
                      role="tab"
                      aria-selected={isCurrent}
                      className="poster-queue-pill-main"
                      onClick={() => {
                        setSelectAllMode(false);
                        setActiveKey(entry.key);
                        setShowOriginalOverview(false);
                      }}
                      title={entry.folder?.name}
                    >
                      {entry.previewUrl ? (
                        <img src={entry.previewUrl} alt="" className="poster-queue-thumb" />
                      ) : (
                        <Folder size={14} className="poster-queue-icon" aria-hidden="true" />
                      )}
                      <span className="poster-queue-name">{label}</span>
                      {entry.folder?.hasIcon && (
                        <Check size={12} className="poster-queue-done" aria-label="Simge uygulandı" />
                      )}
                    </button>
                    <button
                      type="button"
                      className="poster-queue-remove"
                      aria-label={`${label} listeden çıkar`}
                      title="Listeden çıkar"
                      disabled={busy}
                      onClick={() => {
                        if (folderEntries.length <= 2) setSelectAllMode(false);
                        removeEntry(entry.key);
                      }}
                    >
                      <X size={12} />
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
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
            onChange={(e) =>
              updateCurrent((cur) => ({ ...cur, kind: e.target.value as PosterProductionKind }))
            }
            disabled={busy}
          >
            <option value="Dizi">Dizi</option>
            <option value="Mini Dizi">Mini Dizi</option>
            <option value="Belgesel">Belgesel</option>
            <option value="Animasyon">Animasyon</option>
            <option value="Film">Film</option>
          </select>
          <div ref={queryComboRef} className="poster-query-combobox">
            <input
              type="text"
              aria-label="Dizi veya film adı"
              placeholder="Dizi veya film adı"
              value={query}
              onClick={() => {
                if (folderEntries.length > 1) setQueryMenuOpen(true);
              }}
              onChange={(e) => {
                updateCurrent((cur) => ({ ...cur, query: e.target.value }));
                setQueryMenuOpen(false);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  setQueryMenuOpen(false);
                  void search();
                } else if (e.key === "Escape") {
                  setQueryMenuOpen(false);
                }
              }}
              disabled={busy}
            />
            {folderEntries.length > 1 && (
              <button
                type="button"
                className="poster-query-dropdown-btn"
                aria-label="Yüklü yapımlar listesini aç"
                aria-expanded={queryMenuOpen}
                disabled={busy}
                onClick={() => setQueryMenuOpen((v) => !v)}
              >
                <ChevronDown size={15} aria-hidden="true" />
              </button>
            )}
            {queryMenuOpen && folderEntries.length > 1 && (
              <div className="poster-query-dropdown" role="listbox" aria-label="Yüklü yapımlar">
                {folderEntries.map((entry) => {
                  const isActiveItem = !selectAllMode && entry.key === currentEntry.key;
                  const label = entry.selected?.title || entry.folder?.name || entry.query || "Klasör";
                  const yearLabel = entry.selected?.year || entry.year;
                  return (
                    <button
                      key={entry.key}
                      type="button"
                      role="option"
                      aria-selected={isActiveItem}
                      className={`poster-query-option${isActiveItem ? " is-active" : ""}`}
                      onClick={() => {
                        setSelectAllMode(false);
                        setActiveKey(entry.key);
                        setShowOriginalOverview(false);
                        setQueryMenuOpen(false);
                      }}
                    >
                      {entry.previewUrl ? (
                        <img src={entry.previewUrl} alt="" className="poster-query-opt-thumb" />
                      ) : (
                        <Folder size={14} className="poster-queue-icon" aria-hidden="true" />
                      )}
                      <span className="poster-query-opt-title">{label}</span>
                      {yearLabel && <span className="poster-query-opt-year">{yearLabel}</span>}
                      {entry.folder?.hasIcon && (
                        <Check size={13} className="poster-queue-done" aria-label="Simge aktif" />
                      )}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
          <input
            type="text"
            aria-label="Yıl"
            className="poster-year-input"
            placeholder="Yıl"
            maxLength={4}
            value={year}
            onChange={(e) => updateCurrent((cur) => ({ ...cur, year: e.target.value }))}
            onKeyDown={(e) => {
              if (e.key === "Enter") void search();
            }}
            disabled={busy}
          />
          <button
            className="release-primary"
            type="button"
            onClick={() => void search()}
            disabled={busy || !query.trim()}
          >
            <Search size={15} /> Posteri bul
          </button>
        </div>

        {status && (
          <FeedbackNotice
            role="status"
            tone={isError ? "error" : busy ? "progress" : undefined}
            className={isError ? "status-error-banner" : "poster-icon-status"}
          >
            {status}
          </FeedbackNotice>
        )}

        <div className="poster-studio-grid">
          <div className="poster-studio-results-pane">
            {results.length > 0 ? (
              <div className="poster-results-list" role="listbox" aria-label="Poster sonuçları">
                {results.map((item) => {
                  const isCurrent = selected?.id === item.id && selected.provider === item.provider;
                  const display = isCurrent && selected ? selected : item;
                  const detailTr = translateDetailToTr(display.detail);
                  const shownOverview =
                    isCurrent && display.translatedOverview && !showOriginalOverview
                      ? display.translatedOverview
                      : display.overview;
                  return (
                    <button
                      key={`${item.provider}:${item.id}`}
                      type="button"
                      className={isCurrent ? "poster-result-row is-selected" : "poster-result-row"}
                      onClick={() => void selectItem(item)}
                      disabled={busy}
                    >
                      <div className="poster-result-head">
                        <strong>
                          {display.title}
                          {display.year ? ` (${display.year})` : ""}
                        </strong>
                        {display.imdbRating && (
                          <span
                            className={`poster-imdb-pill${display.imdbId ? " is-clickable" : ""}`}
                            role={display.imdbId ? "link" : undefined}
                            tabIndex={display.imdbId ? 0 : undefined}
                            title={
                              display.imdbId
                                ? `${display.imdbVotes ? `${display.imdbVotes} oy · ` : ""}IMDb sayfasını aç (${display.imdbId})`
                                : display.imdbVotes
                                  ? `${display.imdbVotes} oy`
                                  : "IMDb puanı"
                            }
                            onClick={(e) => {
                              if (!display.imdbId) return;
                              e.stopPropagation();
                              void openProductionPage({ site: "imdb", id: display.imdbId });
                            }}
                            onKeyDown={(e) => {
                              if (!display.imdbId) return;
                              if (e.key === "Enter" || e.key === " ") {
                                e.preventDefault();
                                e.stopPropagation();
                                void openProductionPage({ site: "imdb", id: display.imdbId });
                              }
                            }}
                          >
                            <span className="poster-imdb-tag">IMDb</span>
                            <span>★ {display.imdbRating}</span>
                          </span>
                        )}
                      </div>
                      <span className="poster-result-meta">
                        {display.provider === "tvmaze"
                          ? "TVmaze"
                          : display.provider === "tmdb"
                            ? "TMDB"
                            : display.provider === "imdb"
                              ? "IMDb"
                              : "Yerel"}
                        {detailTr ? ` · ${detailTr}` : ""}
                      </span>
                      {isCurrent && (shownOverview || enriching) && (
                        <span className="poster-result-overview">
                          {shownOverview}
                          {enriching && !display.translatedOverview && (
                            <em className="poster-translating-note"> · Türkçeye çevriliyor…</em>
                          )}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            ) : (
              <div className="poster-empty-guide">
                <div className="poster-empty-icon">
                  <Sparkles size={22} />
                </div>
                <strong>Poster &amp; Klasör Simgesi Stüdyosu</strong>
                <p>
                  Birden fazla yapım klasörünü sürükleyip bırakabilir veya yukarıdan ekleyerek her biri için
                  poster bulup aralarında geçiş yapabilirsiniz.
                </p>
                <div className="poster-empty-actions">
                  <button type="button" onClick={() => void pickFolder()} disabled={busy}>
                    <FolderPlus size={14} /> Klasör ekle
                  </button>
                  <button type="button" onClick={() => fileInputRef.current?.click()} disabled={busy}>
                    <Upload size={14} /> Kendi görselini yükle
                  </button>
                </div>
              </div>
            )}

            {selected?.translatedOverview && selected.overview && (
              <div className="poster-translate-bar">
                <span>
                  <Languages size={13} aria-hidden="true" />{" "}
                  {showOriginalOverview ? "Orijinal açıklama gösteriliyor" : "Açıklama otomatik Türkçeye çevrildi"}
                </span>
                <button type="button" className="poster-link-btn" onClick={() => setShowOriginalOverview((v) => !v)}>
                  {showOriginalOverview ? "Türkçeyi göster" : "Orijinali göster"}
                </button>
              </div>
            )}

            {previewUrl && (
              <div className="poster-studio-tools-stack">
                <div className="poster-customize-card">
                  <div className="poster-customize-group">
                    <span className="poster-customize-label">Klasör rengi</span>
                    <div className="poster-color-swatches" role="group" aria-label="Klasör kapağı rengi">
                      {(
                        [
                          { id: "gold", label: "Sarı", swatch: "#eab308" },
                          { id: "slate", label: "Antrasit", swatch: "#334155" },
                          { id: "teal", label: "Turkuaz", swatch: "#0d9488" },
                          { id: "auto", label: "Oto", swatch: "conic-gradient(#0d9488, #eab308, #6366f1, #0d9488)" },
                        ] as const
                      ).map((c) => (
                        <button
                          key={c.id}
                          type="button"
                          className={`poster-color-btn${folderColor === c.id ? " is-active" : ""}`}
                          disabled={busy || (currentHasIcon && !selectAllMode)}
                          onClick={() => updateCurrent((cur) => ({ ...cur, folderColor: c.id }))}
                          title={`Klasör kapağı rengi: ${c.label}`}
                        >
                          <span className="poster-color-dot" style={{ background: c.swatch }} aria-hidden="true" />
                          <span>{c.label}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="poster-customize-group poster-badge-group">
                    <label className="poster-badge-toggle">
                      <input
                        type="checkbox"
                        checked={showSeasonBadge}
                        disabled={busy || (currentHasIcon && !selectAllMode)}
                        onChange={(e) =>
                          updateCurrent((cur) => ({
                            ...cur,
                            showSeasonBadge: e.target.checked,
                            seasonBadge: e.target.checked && !cur.seasonBadge ? "S01" : cur.seasonBadge,
                          }))
                        }
                      />
                      <span>Sezon rozeti</span>
                    </label>
                    <input
                      type="text"
                      className="poster-badge-input"
                      aria-label="Sezon rozeti metni"
                      placeholder="S01"
                      maxLength={6}
                      value={seasonBadge}
                      disabled={busy || !showSeasonBadge || (currentHasIcon && !selectAllMode)}
                      onChange={(e) =>
                        updateCurrent((cur) => ({ ...cur, seasonBadge: e.target.value.toUpperCase() }))
                      }
                    />
                  </div>
                </div>

                {(stylePreviews.folder || gallery.length > 1 || galleryLoading || folderEntries.length > 1) && (() => {
                  const hasGallery = gallery.length > 1 || galleryLoading;
                  const hasQueue = folderEntries.length > 1;
                  const activeSubTab =
                    studioSubTab === "gallery" && !hasGallery
                      ? "styles"
                      : studioSubTab === "queue" && !hasQueue
                        ? hasGallery
                          ? "gallery"
                          : "styles"
                        : studioSubTab;
                  return (
                    <div className="poster-studio-tabbed-card">
                      <div className="poster-studio-subtabs" role="tablist" aria-label="Poster stüdyo araçları">
                        {hasGallery && (
                          <button
                            type="button"
                            role="tab"
                            aria-selected={activeSubTab === "gallery"}
                            className={activeSubTab === "gallery" ? "is-active" : ""}
                            onClick={() => setStudioSubTab("gallery")}
                          >
                            Alternatif Posterler {gallery.length > 1 ? `(${gallery.length})` : ""}
                          </button>
                        )}
                        {stylePreviews.folder && (
                          <button
                            type="button"
                            role="tab"
                            aria-selected={activeSubTab === "styles"}
                            className={activeSubTab === "styles" ? "is-active" : ""}
                            onClick={() => setStudioSubTab("styles")}
                          >
                            3 Stil Karşılaştırma
                          </button>
                        )}
                        {hasQueue && (
                          <button
                            type="button"
                            role="tab"
                            aria-selected={activeSubTab === "queue"}
                            className={activeSubTab === "queue" ? "is-active" : ""}
                            onClick={() => setStudioSubTab("queue")}
                          >
                            Kuyruk ({folderEntries.length})
                          </button>
                        )}
                      </div>

                      {activeSubTab === "gallery" && hasGallery && (
                        galleryLoading && gallery.length <= 1 ? (
                          <p className="poster-subcard-note">Alternatif posterler yükleniyor…</p>
                        ) : (
                          <div className="poster-gallery-grid">
                            {gallery.map((g) => {
                              const isSelectedArt = activeGalleryPath === g.posterPath;
                              const langLabel = g.lang ? g.lang.toUpperCase() : "Yazısız";
                              return (
                                <button
                                  key={g.posterPath}
                                  type="button"
                                  className={`poster-gallery-tile${isSelectedArt ? " is-active" : ""}`}
                                  disabled={busy || (currentHasIcon && !selectAllMode)}
                                  onClick={() => void selectGalleryPoster(g.posterPath)}
                                  title={`Poster seç (${langLabel})`}
                                >
                                  <img src={g.thumbDataUrl} alt="" loading="lazy" />
                                  <span className="poster-gallery-lang">{langLabel}</span>
                                </button>
                              );
                            })}
                          </div>
                        )
                      )}

                      {activeSubTab === "styles" && stylePreviews.folder && (
                        <div className="poster-style-compare-grid">
                          {(
                            [
                              { id: "folder", label: "Klasör Kapağı" },
                              { id: "poster", label: "Sade Poster" },
                              { id: "case", label: "Sinema Kutusu" },
                            ] as const
                          ).map((st) => (
                            <button
                              key={st.id}
                              type="button"
                              className={`poster-style-thumb-btn${iconStyle === st.id ? " is-active" : ""}`}
                              disabled={busy || (currentHasIcon && !selectAllMode)}
                              onClick={() => updateCurrent((cur) => ({ ...cur, iconStyle: st.id }))}
                            >
                              <img src={stylePreviews[st.id]} alt={st.label} />
                              <span>{st.label}</span>
                            </button>
                          ))}
                        </div>
                      )}

                      {activeSubTab === "queue" && hasQueue && (
                        <div className="poster-queue-summary-list">
                          {folderEntries.map((entry) => {
                            const isActiveRow = !selectAllMode && entry.key === currentEntry.key;
                            const stateLabel = entry.folder?.hasIcon
                              ? "Simge aktif"
                              : entry.previewUrl
                                ? "Hazır"
                                : "Bekliyor";
                            const stateClass = entry.folder?.hasIcon
                              ? "is-done"
                              : entry.previewUrl
                                ? "is-ready"
                                : "is-wait";
                            const styleLabel =
                              entry.iconStyle === "folder"
                                ? "Klasör"
                                : entry.iconStyle === "case"
                                  ? "Kutu"
                                  : "Poster";
                            return (
                              <button
                                key={entry.key}
                                type="button"
                                className={`poster-queue-summary-row${isActiveRow ? " is-active" : ""}`}
                                onClick={() => {
                                  setSelectAllMode(false);
                                  setActiveKey(entry.key);
                                  setShowOriginalOverview(false);
                                }}
                              >
                                <span className="poster-qs-name">{entry.folder?.name || entry.selected?.title}</span>
                                <span className="poster-qs-style">
                                  {styleLabel}
                                  {entry.showSeasonBadge && entry.seasonBadge ? ` · ${entry.seasonBadge}` : ""}
                                </span>
                                <span className={`poster-qs-badge ${stateClass}`}>{stateLabel}</span>
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  );
                })()}
              </div>
            )}
          </div>

          <aside className="poster-studio-preview-pane" aria-label="Canlı simge önizlemesi">
            <div className="poster-studio-pane-head">
              <span>Canlı Simge Önizlemesi</span>
              <div className="poster-bg-switch" role="group" aria-label="Gezgin zemini">
                <button
                  type="button"
                  className={stageBg === "light" ? "is-active" : ""}
                  onClick={() => setStageBg("light")}
                  title="Açık Gezgin zemini"
                >
                  <Sun size={12} /> Açık
                </button>
                <button
                  type="button"
                  className={stageBg === "dark" ? "is-active" : ""}
                  onClick={() => setStageBg("dark")}
                  title="Koyu Gezgin zemini"
                >
                  <Moon size={12} /> Koyu
                </button>
              </div>
            </div>

            <div className={`poster-explorer-stage is-${stageBg}`}>
              {activePreviewImg ? (
                <div className="poster-explorer-tile">
                  <img
                    src={activePreviewImg}
                    alt={selected?.title ?? "Poster önizlemesi"}
                    className="poster-preview-img"
                  />
                  <span className="poster-explorer-label">
                    {folder?.name || selected?.title || "Örnek Klasör"}
                  </span>
                </div>
              ) : (
                <div className="poster-explorer-placeholder">
                  <Folder size={48} strokeWidth={1.5} />
                  <span>{folder?.name || "Klasör seçin ve poster arayın"}</span>
                </div>
              )}
            </div>

            <div className="poster-style-picker" role="group" aria-label="Simge stili">
              <button
                type="button"
                className={iconStyle === "folder" ? "is-active" : ""}
                disabled={busy || (currentHasIcon && !selectAllMode)}
                onClick={() => updateCurrent((cur) => ({ ...cur, iconStyle: "folder" }))}
              >
                Klasör Kapağı
              </button>
              <button
                type="button"
                className={iconStyle === "poster" ? "is-active" : ""}
                disabled={busy || (currentHasIcon && !selectAllMode)}
                onClick={() => updateCurrent((cur) => ({ ...cur, iconStyle: "poster" }))}
              >
                Sade Poster
              </button>
              <button
                type="button"
                className={iconStyle === "case" ? "is-active" : ""}
                disabled={busy || (currentHasIcon && !selectAllMode)}
                onClick={() => updateCurrent((cur) => ({ ...cur, iconStyle: "case" }))}
              >
                Sinema Kutusu
              </button>
            </div>
          </aside>
        </div>

        <div className={`action-row poster-icon-actions${unified ? " archive-section-footer" : ""}`}>
          <button
            type="button"
            onClick={() => void restoreIcon()}
            disabled={busy || !folder || !folder.hasIcon}
          >
            <RotateCcw size={15} /> Bu klasörün simgesini geri al
          </button>
          <div className="poster-footer-right">
            {folderEntries.length > 1 && (
              <button
                type="button"
                className="mkv-teal-btn"
                onClick={() => void applyAllReadyIcons()}
                disabled={busy || !selectAllMode || pendingReadyCount === 0}
                title={
                  !selectAllMode
                    ? "Toplu uygulamak için soldaki Tümü kutusunu işaretleyin"
                    : pendingReadyCount === 0
                      ? "Tüm klasörlerde özel simge zaten aktif"
                      : `${pendingReadyCount} klasöre poster simgesi uygula`
                }
              >
                Tümüne uygula ({pendingReadyCount})
              </button>
            )}
            <button
              className="release-primary"
              type="button"
              onClick={() => void applyIcon()}
              disabled={busy || selectAllMode || !folder || !selected || !previewUrl || currentHasIcon}
              title={currentHasIcon ? "Bu klasörde özel simge zaten aktif" : undefined}
            >
              Posteri klasör simgesi yap
            </button>
          </div>
        </div>
      </ArchiveSectionBody>
    </section>
  );
}
