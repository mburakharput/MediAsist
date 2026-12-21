import { describe, expect, it } from "vitest";
import { choiceForDecision, manualProduction, productionEvidence, productionPage, readRememberedProduction, rememberProduction, resolveProduction } from "./productionDetection";
import type { ArchiveSeriesYearsDto } from "./services/native";

const tv = (title: string, kind: ArchiveSeriesYearsDto["productionKind"], year: string): ArchiveSeriesYearsDto => ({
  matchedTitle: title, provider: "tmdb", providerId: 1, productionKind: kind, classificationEvidence: `TMDB: ${kind}`, seriesFirstYear: year, seriesLastYear: year, seasonYears: { "1": [year, year] },
});
const film = (title: string, kind: ArchiveSeriesYearsDto["productionKind"], year: string): ArchiveSeriesYearsDto => ({
  ...tv(title, kind, year), provider: "tmdbMovie", providerId: 2, seasonYears: {},
});
const noMatch: ArchiveSeriesYearsDto = { matchedTitle: "", seriesFirstYear: "", seriesLastYear: "", seasonYears: {} };

describe("production identity and type", () => {
  it("keeps explicit limited series distinct from regular series", () => {
    expect(resolveProduction("Chernobyl.2019.S01E01.mkv", tv("Chernobyl", "Mini Dizi", "2019"))).toMatchObject({ status: "matched", kind: "Mini Dizi", format: "series" });
  });
  it("does not infer limited series from a single season", () => {
    expect(resolveProduction("Cancelled.2021.S01E01.mkv", { ...tv("Cancelled", "Dizi", "2021"), classificationEvidence: undefined })).toMatchObject({ kind: "Dizi", status: "suggested" });
  });
  it("keeps documentary film and series formats separate", () => {
    expect(resolveProduction("Planet.Earth.2006.S01E01.mkv", tv("Planet Earth", "Belgesel", "2006"))).toMatchObject({ kind: "Belgesel", format: "series" });
    expect(resolveProduction("Free.Solo.2018.mkv", noMatch, film("Free Solo", "Belgesel", "2018"))).toMatchObject({ kind: "Belgesel", format: "movie", status: "matched" });
  });
  it("does not treat a filename-only fallback or provider outage as proof", () => {
    expect(resolveProduction("Example.2020.mkv", undefined, { ...noMatch, matchedTitle: "Example", productionKind: "Film", seriesFirstYear: "2020" }).status).toBe("unknown");
    expect(resolveProduction("Example.2020.mkv", undefined, film("Example", "Film", "2020")).status).toBe("suggested");
  });
  it("requires review for competing film and television identities", () => {
    expect(resolveProduction("Same.2020.mkv", tv("Same", "Dizi", "2020"), film("Same", "Film", "2020")).status).toBe("ambiguous");
  });
  it("rejects wrong-year and wrong-title provider matches", () => {
    expect(resolveProduction("Show.2020.S01E01.mkv", tv("Show", "Dizi", "2019")).status).toBe("unknown");
    expect(resolveProduction("Show.2020.S01E01.mkv", tv("Show II", "Dizi", "2020")).status).toBe("unknown");
  });
  it("accepts unambiguous episode matches without a filename year and keeps remakes separate", () => {
    expect(resolveProduction("Show.S01E01.mkv", tv("Show", "Dizi", "2020")).status).toBe("matched");
    expect(productionEvidence("Show.2020.S01E01.mkv")?.group).not.toBe(productionEvidence("Show.2021.S01E01.mkv")?.group);
    expect(productionEvidence("Show.2020.S01E01.mkv")?.group).toBe(productionEvidence("Show.2020.S02E02.mkv")?.group);
    expect(productionEvidence("Show.S04E02.mkv")?.group).toBe(productionEvidence("Show.S04E03/Show.S04E03.mkv")?.group);
  });
  it("requires review when a film result conflicts with an episode marker", () => {
    expect(resolveProduction("Example.2020.S01E01.mkv", undefined, film("Example", "Film", "2020")).status).toBe("ambiguous");
  });
  it("remembers only explicit dated choices and preserves documentary format", () => {
    const source = "Free.Solo.2018.mkv";
    rememberProduction(source, "Belgesel (film)");
    expect(readRememberedProduction(source)).toMatchObject({ kind: "Belgesel", format: "movie", status: "manual" });
    expect(readRememberedProduction("Free.Solo.2019.mkv")).toBeUndefined();
    expect(choiceForDecision(manualProduction("Belgesel (dizi)"))).toBe("Belgesel (dizi)");
    rememberProduction("Unknown.mkv", "Film");
    expect(readRememberedProduction("Unknown.mkv")).toBeUndefined();
    localStorage.removeItem("mediasist.production.confirmed.v1");
  });
  it("extracts primary title before A.K.A. and matches either primary or secondary provider title", () => {
    const source = "Maxton.Hall.The.World.Between.Us.A.K.A.Die.Welt.zwischen.uns.S01E01.720p.10bit.WEBRip.2CH.x265.HEVC-PSA.mkv";
    const ev = productionEvidence(source);
    expect(ev?.title).toBe("Maxton Hall The World Between Us");
    expect(ev?.altTitle).toBe("Die Welt zwischen uns");
    expect(ev?.episode).toBe(true);
    const res = resolveProduction(source, tv("Maxton Hall - The World Between Us", "Dizi", "2024"), undefined);
    expect(res).toMatchObject({ kind: "Dizi", format: "series", status: "matched" });
    const altRes = resolveProduction(source, tv("Die Welt zwischen uns", "Dizi", "2024"), undefined);
    expect(altRes).toMatchObject({ kind: "Dizi", format: "series", status: "matched" });
  });
});

it("uses real provider page IDs, including IMDb leading zeros", () => {
  expect(productionPage({ ...tv("Example", "Dizi", "2020"), provider: "tvmaze", imdbId: "tt0123456" })).toEqual({ site: "imdb", id: "tt0123456" });
  expect(productionPage(film("Example", "Film", "2020"))).toEqual({ site: "tmdbMovie", id: "2" });
  expect(productionPage(tv("Example", "Dizi", "2020"))).toEqual({ site: "tmdbTv", id: "1" });
  expect(productionPage({ ...film("Example", "Film", "2020"), provider: "omdbMovie", imdbId: "tt1234567/evil" })).toBeUndefined();
  expect(productionPage({ ...noMatch, matchedTitle: "Unverified" })).toBeUndefined();
  expect(productionPage({ ...film("Example", "Film", "2020"), candidates: [{ source: "tmdbMovie", id: 1, title: "Example", year: "2020", detail: "" }] })).toBeUndefined();
});
