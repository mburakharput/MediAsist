import { describe, expect, it } from "vitest";
import { choiceForDecision, manualProduction, productionEvidence, readRememberedProduction, rememberProduction, resolveProduction } from "./productionDetection";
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
  it("requires review without a year and keeps remakes separate", () => {
    expect(resolveProduction("Show.S01E01.mkv", tv("Show", "Dizi", "2020")).status).toBe("suggested");
    expect(productionEvidence("Show.2020.S01E01.mkv")?.group).not.toBe(productionEvidence("Show.2021.S01E01.mkv")?.group);
    expect(productionEvidence("Show.2020.S01E01.mkv")?.group).toBe(productionEvidence("Show.2020.S02E02.mkv")?.group);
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
});
