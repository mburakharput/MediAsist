import { describe, expect, it } from "vitest";
import { extractAkaTitle, formatProductionTitle } from "./productionTitleStyle";

describe("production title AKA formatting", () => {
  it.each(["A.k.a", "aka", "AKA", "A.K.A."])("extracts AKA aliases case-insensitively (%s)", (marker) => {
    expect(extractAkaTitle(`Maxton.Hall.The.World.Between.Us.${marker}.Die.Welt.zwischen.uns.S01.DUAL-AUDIO.GER-ENG.720p.mkv`)).toBe("Die Welt zwischen uns");
  });
  it("formats matched and original titles symmetrically", () => {
    expect(formatProductionTitle("The World Between Us", "Die Welt zwischen uns", "matched-dash-original")).toBe("The World Between Us - Die Welt zwischen uns");
    expect(formatProductionTitle("The World Between Us", "Die Welt zwischen uns", "original-paren-matched")).toBe("Die Welt zwischen uns (The World Between Us)");
  });
});

it("extracts the AKA title before season and release metadata", () => {
  expect(extractAkaTitle("Maxton.Hall.The.World.Between.Us.A.K.A.Die.Welt.zwischen.uns.S01.DUAL-AUDIO.GER-ENG.720p.10bit.WEBRip.2CH.x265.HEVC-PSA.mkv"))
    .toBe("Die Welt zwischen uns");
});

it("returns no alias when AKA is followed only by release metadata", () => {
  expect(extractAkaTitle("Example.Show.AKA.S01E01.1080p.WEB-DL.mkv")).toBeUndefined();
});

it("formats all 9 Yapım adı styles and deduplicates shared prefixes cleanly", () => {
  const matched = "Maxton Hall – The World Between Us";
  const original = "Maxton Hall – Die Welt zwischen uns";
  const turkish = "Maxton Hall - Aramızdaki Dünya";
  expect(formatProductionTitle(matched, original, "matched", turkish)).toBe("Maxton Hall - The World Between Us");
  expect(formatProductionTitle(matched, original, "original", turkish)).toBe("Maxton Hall - Die Welt zwischen uns");
  expect(formatProductionTitle(matched, original, "matched-dash-original", turkish)).toBe("Maxton Hall - The World Between Us - Die Welt zwischen uns");
  expect(formatProductionTitle(matched, original, "matched-paren-original", turkish)).toBe("Maxton Hall - The World Between Us (Die Welt zwischen uns)");
  expect(formatProductionTitle(matched, original, "original-dash-matched", turkish)).toBe("Maxton Hall - Die Welt zwischen uns - The World Between Us");
  expect(formatProductionTitle(matched, original, "original-paren-matched", turkish)).toBe("Maxton Hall - Die Welt zwischen uns (The World Between Us)");
  expect(formatProductionTitle(matched, original, "turkish", turkish)).toBe("Maxton Hall - Aramızdaki Dünya");
  expect(formatProductionTitle(matched, original, "turkish-dash-original", turkish)).toBe("Maxton Hall - Aramızdaki Dünya - Die Welt zwischen uns");
  expect(formatProductionTitle(matched, original, "turkish-paren-original", turkish)).toBe("Maxton Hall - Aramızdaki Dünya (Die Welt zwischen uns)");
});
