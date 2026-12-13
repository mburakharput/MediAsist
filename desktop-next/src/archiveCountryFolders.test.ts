import { expect, it } from "vitest";
import { EU_COUNTRY_CODES, suggestedCountryCategory } from "./archiveCountryFolders";

it("automatically groups every EU member in the EU folder", () => {
  expect(EU_COUNTRY_CODES).toHaveLength(27);
  for (const code of EU_COUNTRY_CODES) {
    expect(suggestedCountryCategory([code])).toBe("EU");
  }
});

it("preserves country and co-production folder naming", () => {
  expect(suggestedCountryCategory(["Germany"])).toBe("EU");
  expect(suggestedCountryCategory(["TR"])).toBe("TR");
  expect(suggestedCountryCategory(["GB"])).toBe("UK");
  expect(suggestedCountryCategory(["GB", "US"])).toBe("US & UK");
  expect(suggestedCountryCategory(["FR", "DE"])).toBe("DE & FR");
  expect(suggestedCountryCategory(["FR", "FR"])).toBe("EU");
  expect(suggestedCountryCategory(["US", "FR"])).toBe("US & EU");
  expect(suggestedCountryCategory([])).toBeUndefined();
  expect(suggestedCountryCategory(["unknown country"])).toBeUndefined();
});
