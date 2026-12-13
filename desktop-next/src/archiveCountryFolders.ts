export const EU_COUNTRY_CODES = [
  "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
  "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
] as const;

// EU membership is a fixed archive classification, not a user preference.
const euCountryCodes = new Set<string>(EU_COUNTRY_CODES);

export type ArchiveCountryCategory = string;
const enabledKey = "mediasist.archive.countryFolders";

const names = new Intl.DisplayNames(["tr"], { type: "region" });

export function countryDisplayName(country: string) {
  return /^[a-z]{2}$/i.test(country) ? names.of(country.toUpperCase() === "UK" ? "GB" : country.toUpperCase()) ?? country : country;
}

const internationalNames = new Intl.DisplayNames(["en"], { type: "region", fallback: "none" });
const knownCodes = Array.from("ABCDEFGHIJKLMNOPQRSTUVWXYZ").flatMap((first) =>
  Array.from("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (second) => first + second))
  .filter((code) => internationalNames.of(code) !== undefined);
export function countryCode(country: string) {
  const key = country.trim().toLowerCase();
  if (key === "uk" || key === "united kingdom") return "GB";
  if (key === "united states of america" || key === "usa") return "US";
  if (key === "turkey" || key === "türkiye") return "TR";
  if (/^[a-z]{2}$/.test(key)) return key.toUpperCase();
  // Prefer current EU codes over obsolete aliases (for example DD for Germany).
  return [...EU_COUNTRY_CODES, ...knownCodes].find((code) => internationalNames.of(code)?.toLowerCase() === key
    || countryDisplayName(code).toLowerCase() === key);
}

export function readCountryFoldersEnabled() {
  try { return localStorage.getItem(enabledKey) === "1"; } catch { return false; }
}

export function saveCountryFoldersEnabled(enabled: boolean) {
  try { localStorage.setItem(enabledKey, enabled ? "1" : "0"); } catch { /* Keep the preference for this session. */ }
}

export function suggestedCountryCategory(countries: string[]): ArchiveCountryCategory | undefined {
  const codes = countries.map(countryCode);
  if (codes.length === 0 || codes.some((code) => !code)) return undefined;

  const unique = [...new Set(codes)].filter((code): code is string => Boolean(code));
  const categories = unique.map((code) => code === "GB" ? "UK" : euCountryCodes.has(code) ? "EU" : code);
  return categories.map((category, index) =>
    categories.indexOf(category) === categories.lastIndexOf(category) ? category : unique[index])
    .sort((left, right) => {
      const priority = (value: string) => value === "US" ? 0 : value === "UK" ? 1 : 2;
      return priority(left) - priority(right) || left.localeCompare(right);
    }).join(" & ") || undefined;
}
