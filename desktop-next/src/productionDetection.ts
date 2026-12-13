import type { ArchiveSeriesYearsDto, CustomNamingProfile, YearLookupCandidateDto } from "./services/native";

export type ProductionKind = CustomNamingProfile["kind"];
export type ProductionFormat = "series" | "movie";
export type ProductionChoice = "Dizi" | "Mini Dizi" | "Belgesel (dizi)" | "Belgesel (film)" | "Film";
export interface ProductionDecision {
  kind?: ProductionKind;
  format?: ProductionFormat;
  status: "matched" | "suggested" | "ambiguous" | "unknown" | "manual";
  detail: string;
  result?: ArchiveSeriesYearsDto;
  candidates?: YearLookupCandidateDto[];
}
export const productionChoices: ProductionChoice[] = ["Dizi", "Mini Dizi", "Belgesel (dizi)", "Belgesel (film)", "Film"];
const videoPattern = /\.(mkv|mp4|avi|mov|m4v|wmv|ts|webm|flv|mpg|mpeg)$/i;
const episodePattern = /(?:^|[^\p{L}\d])(?:(?:s\d{1,2}[ ._-]*)?e\d{1,3}|\d{1,2}x\d{1,3})(?!\d)/iu;
export const normalizeProduction = (name: string) => name.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

export function productionEvidence(source: string) {
  const parts = source.replace(/\\/g, "/").split("/");
  const name = parts.pop() ?? "";
  if (!videoPattern.test(name)) return undefined;
  const stem = name.replace(/\.[^.]+$/, "");
  const episode = episodePattern.exec(stem);
  const tech = /(?:^|[. _-])(?:\d{3,4}p|4k|8k|web(?:rip|-?dl)?|bluray|bdrip|hdtv|x26[45]|hevc|av1|remux)(?![\p{L}\d])/iu.exec(stem);
  const prefix = stem.slice(0, Math.min(episode?.index ?? stem.length, tech?.index ?? stem.length));
  const yearMatch = /(?:^|[. _(-])((?:19|20)\d{2})(?=$|[. _)\-])/g;
  const years = [...prefix.matchAll(yearMatch)];
  const yearToken = years[years.length - 1];
  // A title such as 1917 or 2001 must not be mistaken for a release year.
  const hasTitleBeforeYear = Boolean(yearToken && prefix.slice(0, yearToken.index).replace(/[^\p{L}\p{N}]/gu, ""));
  const year = hasTitleBeforeYear ? yearToken![1] : "";
  const title = (year ? prefix.slice(0, yearToken!.index) : prefix).replace(/[._]+/g, " ").replace(/^[ ()-]+|[ ()-]+$/g, "").trim();
  const key = normalizeProduction(title);
  // No-year groups stay within their original directory; a year is required for persistence.
  const group = key ? `${key}|${year}|${episode ? "series" : "movie"}|${year ? "" : parts.join("/").toLowerCase()}` : source;
  return { title, year, episode: Boolean(episode), group, rememberedKey: year && key ? `${key}|${year}|${episode ? "series" : "movie"}` : "" };
}

export function manualProduction(choice: ProductionChoice): ProductionDecision {
  return { kind: choice.startsWith("Belgesel") ? "Belgesel" : choice as ProductionKind,
    format: choice === "Film" || choice === "Belgesel (film)" ? "movie" : "series", status: "manual", detail: "Kullanıcı tarafından seçildi" };
}
export function choiceForDecision(decision: ProductionDecision): ProductionChoice | "" {
  return decision.kind === "Belgesel" ? (decision.format === "movie" ? "Belgesel (film)" : "Belgesel (dizi)") : decision.kind ?? "";
}

export function resolveProduction(source: string, tv?: ArchiveSeriesYearsDto, film?: ArchiveSeriesYearsDto): ProductionDecision {
  const evidence = productionEvidence(source);
  if (!evidence?.title) return { status: "unknown", detail: "Dosyadan güvenilir yapım adı çıkarılamadı." };
  const key = normalizeProduction(evidence.title);
  const valid = (result: ArchiveSeriesYearsDto | undefined) => Boolean(result?.provider && result.providerId && result.productionKind && !result.candidates?.length
    && (normalizeProduction(result.matchedTitle) === key || result.identityMatched === true)
    && (!evidence.year || result.seriesFirstYear === evidence.year));
  const possible = (result: ArchiveSeriesYearsDto | undefined) => Boolean(result?.candidates?.some(candidate => normalizeProduction(candidate.title) === key
    && (!evidence.year || candidate.year === evidence.year)));
  const tvValid = valid(tv) && (tv?.provider === "tvmaze" || tv?.provider === "tmdb") && tv.productionKind !== "Film";
  const filmValid = valid(film) && (film?.provider === "tmdbMovie" || film?.provider === "omdbMovie") && (film.productionKind === "Film" || film.productionKind === "Belgesel");
  const candidates = [ ...(tv?.candidates ?? []), ...(film?.candidates ?? []) ];
  const matchedCandidates = [tvValid ? tv : undefined, filmValid ? film : undefined].flatMap(result => result?.provider && result.providerId && result.provider !== "omdbMovie" ? [{ source: result.provider, id: result.providerId, title: result.matchedTitle, year: result.seriesFirstYear, detail: result.classificationEvidence ?? result.provider, posterUrl: result.posterUrl }] : []);
  if ((tvValid && filmValid) || possible(tv) || possible(film)) return { status: "ambiguous", detail: "Birden fazla olası yapım var; türü veya yapımı seçin.", candidates: [...matchedCandidates, ...candidates] };
  const result = tvValid ? tv : filmValid ? film : undefined;
  if (!result?.productionKind) return { status: "unknown", detail: "Sağlayıcıdan doğrulanabilir eşleşme alınamadı.", candidates };
  const format = tvValid ? "series" : "movie";
  if (evidence.episode && format === "movie") return { status: "ambiguous", detail: "Bölüm numarası ile film eşleşmesi çelişiyor.", candidates: [...matchedCandidates, ...candidates] };
  // An explicit provider classification and identity/year are required for automatic acceptance.
  const matched = Boolean(evidence.year && result.classificationEvidence && (evidence.episode || (tv !== undefined && film !== undefined)) && (format === "series" ? evidence.episode : !evidence.episode));
  return { kind: result.productionKind, format, status: matched ? "matched" : "suggested", result,
    detail: `${result.matchedTitle} (${result.seriesFirstYear || "yıl bilinmiyor"}) · ${result.classificationEvidence || result.provider}${matched ? "" : " · Kullanıcı doğrulaması gerekli"}` };
}

const storageKey = "mediasist.production.confirmed.v1";
export function readRememberedProduction(source: string): ProductionDecision | undefined {
  const key = productionEvidence(source)?.rememberedKey;
  if (!key) return;
  try {
    const value: unknown = JSON.parse(localStorage.getItem(storageKey) ?? "{}")[key];
    if (productionChoices.includes(value as ProductionChoice)) return manualProduction(value as ProductionChoice);
  } catch { /* no persistent storage */ }
}
export function rememberProduction(source: string, choice: ProductionChoice) {
  const key = productionEvidence(source)?.rememberedKey;
  if (!key) return;
  try {
    const data = JSON.parse(localStorage.getItem(storageKey) ?? "{}");
    data[key] = choice;
    localStorage.setItem(storageKey, JSON.stringify(Object.fromEntries(Object.entries(data).slice(-500))));
  } catch { /* no persistent storage */ }
}
