export type ProductionTitleStyle =
  | "original"
  | "matched"
  | "matched-dash-original"
  | "matched-paren-original"
  | "original-dash-matched"
  | "original-paren-matched"
  | "turkish"
  | "turkish-dash-original"
  | "turkish-paren-original"
  | "original-dash-turkish"
  | "original-paren-turkish"
  | "matched-dash-turkish"
  | "matched-paren-turkish"
  | "turkish-dash-matched"
  | "turkish-paren-matched";

export function extractAkaTitle(source: string): string | undefined {
  const filename = source.split(/[\\/]/).pop() ?? source;
  const name = filename.replace(/\.[^.]+$/, "");
  // Accept AKA, A.K.A., A.k.a and punctuation/spacing variants.
  const marker = /(?:^|[._\s-])(?:a[._\s]*k[._\s]*a\.?|aka)(?=$|[._\s-])\s*[._\s-]*/i.exec(name);
  if (!marker) return undefined;
  const tail = name.slice(marker.index + marker[0].length);
  const technical = /(?:^|[._\s-]+)(?:S\d{1,2}(?:E\d{1,3})?|\d{1,2}x\d{2,3}|DUAL(?:[-_. ]?AUDIO)?|MULTI(?:[-_. ]?AUDIO)?|2160p|1080p|720p|480p|WEB[-_. ]?(?:DL|Rip)|Blu[-_. ]?Ray|BDRip|BRRip|HDRip|HDTV|DVDRip|x264|x265|H\.?264|H\.?265|HEVC|AV1|AAC\d*|DDP?\d?(?:\.\d)?|DTS(?:[-_. ]?HD)?|10bit|8bit|PSA|YIFY|RARBG)(?=$|[._\s-])/i;
  const cut = technical.exec(tail);
  const alias = (cut ? tail.slice(0, cut.index) : tail)
    .replace(/[._]+/g, " ")
    .replace(/\s+/g, " ")
    .replace(/^[\s._-]+|[\s._-]+$/g, "")
    .trim();
  return alias.length >= 2 ? alias : undefined;
}

const MINOR_TITLE_WORDS = new Set([
  "ve", "veya", "ya", "da", "de", "ile", "ki", "mi", "mı", "mu", "mü",
  "ama", "fakat", "lakin", "ancak", "için", "gibi",
  "a", "an", "the", "and", "or", "nor", "but", "for", "yet", "so",
  "as", "at", "by", "in", "of", "on", "to", "vs", "via",
  "und", "oder", "der", "die", "das", "des", "dem", "den", "ein", "eine",
  "von", "zu", "et", "ou", "le", "la", "les", "du", "y", "o", "el",
  "los", "las", "del", "e", "il", "di",
]);

function capitalizeSegment(segment: string, turkishLocale: boolean): string {
  if (!segment) return "";
  const first = segment[0];
  if (first !== first.toLocaleLowerCase("tr-TR") || first === first.toLocaleUpperCase("tr-TR")) {
    return segment;
  }
  const rest = segment.slice(1);
  if ([...rest].some((ch) => ch !== ch.toLocaleLowerCase("tr-TR") && ch === ch.toLocaleUpperCase("tr-TR"))) {
    return segment;
  }
  const upper = turkishLocale && first === "i" ? "İ" : first.toLocaleUpperCase("en-US");
  return upper + rest;
}

export function titleCaseProductionTitle(title: string): string {
  const normalized = title.replace(/[–—]/g, "-");
  const turkishLocale = /[ğĞşŞıİ]/.test(normalized);
  const words = normalized.trim().split(/\s+/).filter(Boolean);
  let forceCap = true;
  return words.map((word, idx) => {
    if (/^[-–—:/&]$/.test(word)) {
      forceCap = true;
      return word;
    }
    const match = /^([^\p{L}\p{N}]*)([\p{L}\p{N}][\p{L}\p{N}'’.-]*[\p{L}\p{N}]|[\p{L}\p{N}])([^\p{L}\p{N}]*)$/u.exec(word);
    if (!match) {
      forceCap = /[:\-–—]$/.test(word);
      return word;
    }
    const [, lead, core, trail] = match;
    const afterOpen = /[([{"']$/.test(lead);
    const isEdge = idx === 0 || forceCap || afterOpen;
    const lowerCore = core.replace(/İ/g, "i").toLocaleLowerCase("en-US");
    const letters = core.replace(/[^\p{L}]/gu, "");
    const isAllCapsAcronym = letters.length >= 2 && letters === letters.toLocaleUpperCase("en-US");
    let nextCore: string;
    if (!isEdge && !isAllCapsAcronym && MINOR_TITLE_WORDS.has(lowerCore)) {
      nextCore = lowerCore;
    } else if (core.includes("-")) {
      nextCore = core.split("-").map((part) => capitalizeSegment(part, turkishLocale)).join("-");
    } else {
      nextCore = capitalizeSegment(core, turkishLocale);
    }
    forceCap = /[:\-–—]$/.test(trail);
    return `${lead}${nextCore}${trail}`;
  }).join(" ");
}

export function filenameTitleSlug(title: string, separator = "."): string {
  const cased = titleCaseProductionTitle(title);
  if (separator === "." || separator === "_") {
    const joined = cased
      .split(/\s+/)
      .filter((part) => part && part !== "-" && part !== "–" && part !== "—")
      .join(separator);
    return joined.replace(new RegExp(`([,;])\\${separator}+`, "g"), "$1");
  }
  return cased;
}

export function formatProductionTitle(
  matched: string,
  original: string | undefined,
  style: ProductionTitleStyle,
  turkish?: string,
): string {
  const canonical = matched.replace(/[–—]/g, "-").trim();
  const alias = original?.replace(/[–—]/g, "-").trim();
  const tr = turkish?.replace(/[–—]/g, "-").trim();
  const distinctAlias = alias && alias.toLocaleLowerCase() !== canonical.toLocaleLowerCase() ? alias : undefined;
  const distinctTr = tr && tr.toLocaleLowerCase() !== canonical.toLocaleLowerCase() ? tr : undefined;
  const stripSharedPrefix = (primary: string, secondary: string): string => {
    const splitSep = /\s*(?:[–—-]\s+|\s+[–—-]\s+|:\s+)/;
    const pMatch = splitSep.exec(primary);
    const sMatch = splitSep.exec(secondary);
    if (!pMatch || !sMatch) return secondary;
    const pPrefix = primary.slice(0, pMatch.index).trim();
    const sPrefix = secondary.slice(0, sMatch.index).trim();
    const sRest = secondary.slice(sMatch.index + sMatch[0].length).trim();
    if (pPrefix.length >= 3 && sRest.length >= 2 && pPrefix.toLocaleLowerCase() === sPrefix.toLocaleLowerCase()) {
      return sRest;
    }
    return secondary;
  };
  const pair = (a: string | undefined, b: string | undefined, fmt: "dash" | "paren") => {
    if (a && b && a.toLocaleLowerCase() !== b.toLocaleLowerCase()) {
      const compactB = stripSharedPrefix(a, b);
      return fmt === "dash" ? `${a} - ${compactB}` : `${a} (${compactB})`;
    }
    return a || b || canonical;
  };
  switch (style) {
    case "matched": return canonical;
    case "original": return distinctAlias ?? canonical;
    case "matched-dash-original": return pair(canonical, distinctAlias, "dash");
    case "matched-paren-original": return pair(canonical, distinctAlias, "paren");
    case "original-dash-matched": return pair(distinctAlias, canonical, "dash");
    case "original-paren-matched": return pair(distinctAlias, canonical, "paren");
    case "turkish": return distinctTr ?? canonical;
    case "turkish-dash-original": return pair(distinctTr ?? canonical, distinctAlias, "dash");
    case "turkish-paren-original": return pair(distinctTr ?? canonical, distinctAlias, "paren");
    case "original-dash-turkish": return pair(distinctAlias, distinctTr ?? canonical, "dash");
    case "original-paren-turkish": return pair(distinctAlias, distinctTr ?? canonical, "paren");
    case "matched-dash-turkish": return pair(canonical, distinctTr, "dash");
    case "matched-paren-turkish": return pair(canonical, distinctTr, "paren");
    case "turkish-dash-matched": return pair(distinctTr, canonical, "dash");
    case "turkish-paren-matched": return pair(distinctTr, canonical, "paren");
  }
}
