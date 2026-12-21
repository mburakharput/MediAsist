import { formatTimestampMs } from "./VirtualizedSubtitleTable";
import type {
  NativeTurkishProposalDto,
  SubtitleCue,
  SubtitleQualityFinding,
} from "./services/native";

export type AuditCategory = "timing" | "read" | "hi" | "format" | "spell";

export interface AuditThresholds {
  maxCps: number;
  maxLineChars: number;
  minDurationMs: number;
  maxDurationMs: number;
  minGapMs: number;
}

export const DEFAULT_AUDIT_THRESHOLDS: AuditThresholds = {
  maxCps: 20,
  maxLineChars: 50,
  minDurationMs: 500,
  maxDurationMs: 7000,
  minGapMs: 80,
};

export interface AuditFix {
  kind: "replaceText" | "setTimes" | "deleteCue" | "replaceBlock";
  removeCount?: number;
  replacementCues?: SubtitleCue[];
  newText?: string;
  newStart?: number;
  newEnd?: number;
}

export interface AuditItem {
  id: string;
  cat: AuditCategory;
  catLabel: string;
  cueIndex: number;
  timeText: string;
  desc: string;
  oldPreview: string;
  nextPreview: string;
  auto: boolean;
  fix?: AuditFix;
  /** Exact cue examined by this finding; prevents applying a stale suggestion. */
  sourceCue?: SubtitleCue;
  evidence?: string;
}

const CAT_LABELS: Record<AuditCategory, string> = {
  timing: "Zamanlama",
  read: "Okuma & Satır",
  hi: "HI & İmza",
  format: "Biçim & Noktalama",
  spell: "Yazım & İmla",
};

function stripTags(text: string): string {
  return text.replace(/<[^>]*>/g, "").replace(/\{\\[^}]*\}/g, "");
}

/** Show otherwise invisible whitespace in the audit, never in the saved subtitle. */
export function auditTextPreview(text: string, showLineBreak = true): string {
  const spaced = text.replace(/ /g, "·").replace(/\t/g, "⇥");
  return showLineBreak ? spaced.replace(/\r\n|\r|\n/g, "↵\n") : spaced.replace(/\r\n|\r/g, "\n");
}

export function isWhitespaceFinding(item: AuditItem): boolean {
  return /^(?:f-ws|r-brk|r-lines|r-len)-/.test(item.id);
}

/** Native Rust offsets are UTF-8 bytes, not JavaScript UTF-16 code units. */
function verifiedProposalRange(text: string, proposal: NativeTurkishProposalDto): [number, number] | undefined {
  if (!Number.isInteger(proposal.start) || !Number.isInteger(proposal.end) || proposal.start < 0 || proposal.end <= proposal.start) return;
  const encoder = new TextEncoder();
  const bytes = encoder.encode(text);
  if (proposal.end > bytes.length) return;
  try {
    const decoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });
    const prefix = decoder.decode(bytes.subarray(0, proposal.start));
    const match = decoder.decode(bytes.subarray(proposal.start, proposal.end));
    if (match !== proposal.phrase || !match) return;
    return [prefix.length, prefix.length + match.length];
  } catch { return; }
}

function wrapBalanced(text: string, maxChars: number): string {
  const flat = text.replace(/\s*\n\s*/g, " ").replace(/\s+/g, " ").trim();
  if (flat.length <= maxChars) return flat;
  const words = flat.split(" ");
  if (words.length < 2) return flat;
  const target = Math.min(maxChars, Math.ceil(flat.length / 2));
  let bestSplit = 1;
  let bestScore = Infinity;
  let leftLen = 0;
  for (let i = 0; i < words.length - 1; i++) {
    leftLen += (i > 0 ? 1 : 0) + words[i].length;
    const rightLen = flat.length - leftLen - 1;
    const overflow = Math.max(0, leftLen - maxChars) * 5 + Math.max(0, rightLen - maxChars) * 5;
    const score = Math.abs(leftLen - target) + overflow;
    if (score < bestScore) {
      bestScore = score;
      bestSplit = i + 1;
    }
  }
  return `${words.slice(0, bestSplit).join(" ")}\n${words.slice(bestSplit).join(" ")}`;
}

const MOJIBAKE_RE = /(?:Ã[\x80-\xBF]|Ä[\x80-\xBF]|Å[\x80-\xBF]|â€[™“”–—¦])/;

function repairMojibake(text: string): string {
  const pairs: [string, string][] = [
    ["Ã§", "ç"], ["Ã‡", "Ç"],
    ["Ä±", "ı"], ["Ä°", "İ"],
    ["ÄŸ", "ğ"], ["Äž", "Ğ"],
    ["Ã¶", "ö"], ["Ã–", "Ö"],
    ["ÅŸ", "ş"], ["Åž", "Ş"],
    ["Ã¼", "ü"], ["Ãœ", "Ü"],
    ["Ã©", "é"], ["Ã¨", "è"], ["Ã ", "à"], ["Ã¡", "á"],
    ["â€™", "’"], ["â€œ", "“"], ["â€\x9d", "”"], ["â€“", "–"], ["â€”", "—"], ["â€¦", "…"],
  ];
  let out = text;
  for (const [bad, good] of pairs) {
    out = out.split(bad).join(good);
  }
  return out;
}

const HI_FULL_LINE_RE = /^(?:\[[^\]]+\]|\([^)]+\))$/i;
const MUSIC_ONLY_RE = /^[♪♫\s]+$/;
const MUSIC_LINE_RE = /[♪♫]/;
const LYRIC_PRONOUN_RE =
  /\b(?:ben|beni|bana|benim|sen|seni|sana|senin|biz|bizi|bize|bizim|siz|sizi|aşkım|kalbim|canım|sevgilim|i|i'm|i'll|i've|you|you're|me|my|we|we're|our|baby|darling|honey)\b/iu;
const HI_MUSIC_DESC_RE =
  /^(?:(?:[\p{L}\d'-]+\s+){0,3}(?:müzi(?:k|ği)|melodi(?:si)?|jenerik(?:\s+müziği)?|enstrümantal)|(?:[\p{L}\d'-]+\s+){0,2}(?:müzik|şarkı|piyano|gitar|keman|davul|orkestra|saksafon|trompet|flüt|çello|radyo|koro)\s+(?:çalar|çalıyor|başlar|biter|kesilir|sürer|yükselir|alçalır|devam\s+eder|duyulur|sesi|müziği)|(?:ıslık\s+çalar|mırıldanır|şarkı\s+söyler|müzik\s+efekti)|(?:[\p{L}\d'-]+\s+){0,3}(?:music|theme(?:\s+(?:music|song))?|instrumental|score|soundtrack)(?:\s+(?:plays|playing|continues|fades|stops|swells|builds|ends|starts|resumes))?|(?:[\p{L}\d'-]+\s+){0,2}(?:song|piano|guitar|violin|drums|orchestra|synth|bass|choir|radio)\s+(?:plays|playing|continues|fades|stops|ends)|(?:humming|whistling|vocalizing|singing\s+(?:continues|fades|in\s+distance)))$/iu;

function isHiMusicCue(plain: string): boolean {
  const inner = plain.replace(/[♪♫]/g, "").trim();
  if (!inner) return true;
  if (/^(?:\[[^\]]+\]|\([^)]+\))$/.test(inner)) return true;
  const normalized = inner.replace(/[.!?,;…–—-]+$/g, "").replace(/\s+/g, " ").trim();
  const wordCount = normalized.split(" ").filter(Boolean).length;
  if (wordCount === 0 || wordCount > 6) return false;
  if (LYRIC_PRONOUN_RE.test(normalized)) return false;
  return HI_MUSIC_DESC_RE.test(normalized);
}
const HI_INLINE_BRACKET_RE = /\s*(?:\[[^\]]+\]|\([^)]+\))\s*/g;
const HI_SPEAKER_PREFIX_RE = /^(-\s*)?(?:[A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ0-9 .'-]{1,22}):\s+/;
const CERTAIN_SIGNATURE_RE =
  /(?:(?:çeviren|çeviri|çevirmen|senkron|altyazı)\s*[:=]|subtitles?\s+by|synced?\s+(?:and\s+corrected\s+)?by|translated\s+by|rip\s+by|opensubtitles|turkcealtyazi|altyazi\.org|subscene|addic7ed|podnapisi|divxplanet|planetdp|https?:\/\/|www\.[a-z0-9-]+\.[a-z]{2,}|t\.me\/)/iu;
const CREDIT_LINE_RE = /^(.{2,80}?)(?:\s*[:=–—]\s*|\s+by\s+)([@\p{L}\p{N}][\p{L}\p{N}_.@ -]{0,48})$/iu;
const CREDIT_ROLE_RE = /^(?:tv[\s-]*)?rip(?:per)?$|^(?:düzen(?:leme|leyen)?|edit(?:ed|ing|or)?|encode[rd]?|kodlayan|çeviri|çeviren|çevirmen|translat(?:ed|ion|or)|senkron(?:izasyon)?|sync(?:ed)?|timing|zamanlama|altyazı|subtitles?)$/iu;

function isStandaloneReleaseCredit(text: string): boolean {
  const match = CREDIT_LINE_RE.exec(text.replace(/\s+/g, " "));
  if (!match) return false;
  return match[1].trim().split(/\s+(?:ve|and)\s+|\s*[,/&+]\s*/iu)
    .every((role) => CREDIT_ROLE_RE.test(role));
}

const SUSPECT_SIGNATURE_RE = /(?:iyi\s+seyirler|keyifli\s+seyirler|düzenleme\s*[:=])/iu;

function hasPositionTag(text: string): boolean {
  return /\{[^}]*\\(?:an[1-9](?![0-9])|a(?:1[01]|[1-9])(?![0-9])|pos\s*\(|move\s*\()/i.test(text);
}

function cleanHiText(raw: string) {
  if (hasPositionTag(raw)) {
    return { text: raw, reasons: [] as (string | false)[] };
  }
  let removedEffects = false;
  let removedSpeaker = false;
  const plainAll = stripTags(raw);
  const isAllCapsCaption = /[A-ZÇĞİÖŞÜ]/.test(plainAll) && !/[a-zçğıöşü]/.test(plainAll);
  const isPositionedSign = cuePositionKey(raw) !== "an2";
  const cleanedLines = raw
    .split("\n")
    .map((line) => {
      let l = line.trim();
      if (HI_FULL_LINE_RE.test(stripTags(l).trim()) || /^[♪♫]+$/.test(l)) {
        removedEffects = true;
        return "";
      }
      const withoutEffects = l.replace(HI_INLINE_BRACKET_RE, " ").trim();
      if (withoutEffects !== l) removedEffects = true;
      let withoutSpeaker = withoutEffects;
      if (!isAllCapsCaption && !isPositionedSign) {
        const speakerMatch = HI_SPEAKER_PREFIX_RE.exec(withoutEffects);
        if (speakerMatch) {
          const matchedPrefix = speakerMatch[0];
          const remainder = withoutEffects.slice(matchedPrefix.length).trim();
          const isClockTime = /\d:\s+$/.test(matchedPrefix) && /^\d/.test(remainder);
          if (!isClockTime && remainder.length > 0) {
            withoutSpeaker = `${speakerMatch[1] ?? ""}${remainder}`.trim();
          }
        }
      }
      if (withoutSpeaker !== withoutEffects) removedSpeaker = true;
      return withoutSpeaker === "-" ? "" : withoutSpeaker;
    })
    .filter(Boolean);
  const reasons = [
    removedEffects && "İşitme engelli betimlemesini kaldır",
    removedSpeaker && "Konuşmacı etiketini kaldır",
  ].filter(Boolean);
  return { text: cleanedLines.join("\n"), reasons };
}

function fixUnclosedHtmlTags(text: string): string | null {
  const stack: string[] = [];
  for (const match of text.matchAll(/<(\/?)(i|b|u|font)\b[^>]*>/gi)) {
    const tag = match[2].toLowerCase();
    if (match[1]) {
      if (stack.pop() !== tag) return null;
    } else {
      stack.push(tag);
    }
  }
  return stack.length ? text + stack.reverse().map((tag) => `</${tag}>`).join("") : null;
}

function cuePositionKey(text: string): string {
  const posMatch = /\{[^}]*\\pos\s*\(([^)]+)\)/i.exec(text);
  if (posMatch) return `pos:${posMatch[1].replace(/\s+/g, "")}`;
  const moveMatch = /\{[^}]*\\move\s*\(([^)]+)\)/i.exec(text);
  if (moveMatch) return `move:${moveMatch[1].replace(/\s+/g, "")}`;
  const anMatch = /\{[^}]*\\an([1-9])(?![0-9])/i.exec(text);
  if (anMatch) return `an${anMatch[1]}`;
  const aMatch = /\{[^}]*\\a([0-9]+)/i.exec(text);
  if (aMatch) return aMatch[1] === "2" ? "an2" : `a${aMatch[1]}`;
  return "an2";
}

function cleanFormatting(text: string) {
  const protectedToken = /(<[^<>]+>|\{\\[^}]+\})|(?:https?:\/\/|www\.)[^\s<>]+/gi;
  const reasons = new Set<string>();
  const evidence: string[] = [];
  const rawLines = text.split("\n");
  const formatted = rawLines.map((line, lineIndex) => {
    // Map visible characters back to the source without editing the markup or URLs.
    const offsets: number[] = [];
    let visible = "";
    let cursor = 0;
    function appendText(end: number) {
      visible += line.slice(cursor, end);
      for (let index = cursor; index < end; index++) offsets.push(index);
    }
    for (const token of line.matchAll(protectedToken)) {
      appendText(token.index);
      if (!token[1]) {
        visible += "\ufffc";
        offsets.push(token.index);
      }
      cursor = token.index + token[0].length;
    }
    appendText(line.length);

    const removed = new Set<number>();
    const lineReasons = new Map<string, number>();
    function removeSpaces(pattern: RegExp, reason: string, keepFirst = false) {
      for (const match of visible.matchAll(pattern)) {
        for (let index = match.index + (keepFirst ? 1 : 0); index < match.index + match[0].length; index++) {
          const offset = offsets[index];
          if (offset !== undefined && /[ \t]/.test(line[offset]) && !removed.has(offset)) {
            removed.add(offset);
            reasons.add(reason);
            lineReasons.set(reason, (lineReasons.get(reason) ?? 0) + 1);
          }
        }
      }
    }
    const isFirstLine = lineIndex === 0;
    const isLastLine = lineIndex === rawLines.length - 1;
    // Blok başı/sonundaki boşlukları temizle; çok satırlı altyazıda satır geçişindeki
    // tek normal boşluğu (\n öncesi veya sonrası) hata sayma (sekme veya 2+ boşluk yine yakalanır).
    if (isFirstLine) {
      removeSpaces(/^[ \t]+/g, "Satır başı veya sonundaki boşluğu kaldır");
    } else {
      removeSpaces(/^(?:[ \t]*\t[ \t]*| {2,})/g, "Satır başı veya sonundaki boşluğu kaldır");
    }
    if (isLastLine) {
      removeSpaces(/[ \t]+$/g, "Satır başı veya sonundaki boşluğu kaldır");
    } else {
      removeSpaces(/(?:[ \t]*\t[ \t]*| {2,})$/g, "Satır başı veya sonundaki boşluğu kaldır");
    }
    removeSpaces(/[ \t]+(?=[,!?;:])/g, "Noktalama işaretinden önceki boşluğu kaldır");
    removeSpaces(/[ \t]{2,}/g, "Fazla boşluğu teke indir", true);

    const dash = /^[ \t]*-(?=\p{L})/u.exec(visible);
    const spaceAfter = dash ? offsets[dash[0].length - 1] : -1;
    if (dash) {
      reasons.add("Diyalog tiresinden sonra boşluk ekle");
      lineReasons.set("Diyalog tiresinden sonra boşluk ekle", 1);
    }
    for (const [reason, count] of lineReasons) {
      evidence.push(`${lineIndex + 1}. metin satırı: ${count} ${reason.startsWith("Diyalog") ? "boşluk eklenecek" : "boşluk karakteri kaldırılacak"} (${reason})`);
    }

    let result = "";
    for (let index = 0; index < line.length; index++) {
      if (!removed.has(index)) result += line[index];
      if (index === spaceAfter) result += " ";
    }
    return result;
  }).join("\n");
  return { text: formatted, reasons: [...reasons], evidence: evidence.join(" · ") };
}

export function runUnifiedSubtitleAudit(
  cues: SubtitleCue[],
  thresholds: AuditThresholds,
  nativeQuality: SubtitleQualityFinding[],
  turkishProposals: NativeTurkishProposalDto[],
): AuditItem[] {
  const items: AuditItem[] = [];
  let seq = 1;
  const nextId = (prefix: string, idx: number) => `${prefix}-${idx}-${seq++}`;

  const repairedTags = new Set<number>();

  for (let i = 0; i < cues.length; i++) {
    const cue = cues[i];
    const next = cues[i + 1];
    const timeText = formatTimestampMs(cue.start);
    const dur = cue.end - cue.start;
    const plain = stripTags(cue.text).trim();
    const lines = cue.text.split("\n");

    // 1. TIMING
    if (dur <= 0) {
      const fixedEnd = cue.start + Math.max(thresholds.minDurationMs, 1000);
      items.push({
        id: nextId("t-inv", i),
        cat: "timing",
        catLabel: CAT_LABELS.timing,
        cueIndex: i,
        timeText,
        desc: "Bitiş zamanı başlangıçtan küçük veya eşit",
        oldPreview: `${formatTimestampMs(cue.start)} → ${formatTimestampMs(cue.end)}`,
        nextPreview: `${formatTimestampMs(cue.start)} → ${formatTimestampMs(fixedEnd)}`,
        auto: false,
        fix: { kind: "setTimes", newStart: cue.start, newEnd: fixedEnd },
      });
    } else {
      const sameScreenPosition = !next || cuePositionKey(cue.text) === cuePositionKey(next.text);
      if (next && sameScreenPosition && next.end > next.start && cue.start < next.end && cue.end > next.start) {
        const overlapMs = Math.min(cue.end, next.end) - Math.max(cue.start, next.start);
        const proposedEnd = Math.max(cue.start + 1, next.start - 10);
        const canShorten = proposedEnd <= next.start && proposedEnd < cue.end;
        items.push({
          id: nextId("t-ov", i),
          cat: "timing",
          catLabel: CAT_LABELS.timing,
          cueIndex: i,
          timeText,
          desc: `Sonraki satırla ${overlapMs} ms çakışıyor`,
          oldPreview: formatTimestampMs(cue.end),
          nextPreview: canShorten ? formatTimestampMs(proposedEnd) : "Videoyla incele",
          auto: canShorten,
          fix: canShorten ? { kind: "setTimes", newStart: cue.start, newEnd: proposedEnd } : undefined,
        });
      } else if (next && sameScreenPosition && next.start >= cue.end && next.start - cue.end < thresholds.minGapMs) {
        const gap = next.start - cue.end;
        const proposedEnd = next.start - thresholds.minGapMs;
        items.push({
          id: nextId("t-gap", i),
          cat: "timing",
          catLabel: CAT_LABELS.timing,
          cueIndex: i,
          timeText,
          desc: `Sonraki satırla ara boşluk çok az (${gap} ms < ${thresholds.minGapMs} ms)`,
          oldPreview: `${gap} ms boşluk`,
          nextPreview: proposedEnd > cue.start ? `${thresholds.minGapMs} ms yap` : "Videoyla incele",
          auto: false,
          fix: proposedEnd > cue.start && proposedEnd < cue.end
            ? { kind: "setTimes", newStart: cue.start, newEnd: proposedEnd }
            : undefined,
        });
      }

      if (dur < thresholds.minDurationMs) {
        const maxAllowed = next ? Math.max(cue.end, next.start - thresholds.minGapMs) : cue.start + thresholds.minDurationMs;
        const proposedEnd = Math.min(cue.start + thresholds.minDurationMs, maxAllowed);
        items.push({
          id: nextId("t-short", i),
          cat: "timing",
          catLabel: CAT_LABELS.timing,
          cueIndex: i,
          timeText,
          desc: `Çok kısa görünme süresi (${dur} ms < ${thresholds.minDurationMs} ms)`,
          oldPreview: `${dur} ms`,
          nextPreview: proposedEnd > cue.end ? `${proposedEnd - cue.start} ms’ye uzat` : "Videoyla incele",
          auto: false,
          fix: proposedEnd > cue.end ? { kind: "setTimes", newStart: cue.start, newEnd: proposedEnd } : undefined,
        });
      } else if (dur > thresholds.maxDurationMs) {
        items.push({
          id: nextId("t-long", i),
          cat: "timing",
          catLabel: CAT_LABELS.timing,
          cueIndex: i,
          timeText,
          desc: `Çok uzun görünme süresi (${(dur / 1000).toFixed(1)} sn > ${(thresholds.maxDurationMs / 1000).toFixed(1)} sn)`,
          oldPreview: `${(dur / 1000).toFixed(1)} sn`,
          nextPreview: "Videoyla incele",
          auto: false,
        });
      }
    }

    // 2. READABILITY & LINE LAYOUT
    if (dur > 0 && plain.length > 0) {
      const cps = plain.replace(/\s+/g, " ").length / (dur / 1000);
      if (cps > thresholds.maxCps) {
        items.push({
          id: nextId("r-cps", i),
          cat: "read",
          catLabel: CAT_LABELS.read,
          cueIndex: i,
          timeText,
          desc: `Hızlı okuma (${cps.toFixed(1)} K/s — sınır ≤${thresholds.maxCps} K/s)`,
          oldPreview: `${(dur / 1000).toFixed(2)} sn · ${plain.length} krk`,
          nextPreview: "Videoyla incele / kısalt",
          auto: false,
        });
      }
    }

    const canReflow = !/<[^>]*>|\{\\[^}]*\}/.test(cue.text)
      && !lines.some((line) => /^\s*[-–—]/.test(line));
    const validWrap = (candidate: string) => canReflow && candidate !== cue.text
      && candidate.split("\n").length <= 2
      && candidate.split("\n").every((line) => line.length <= thresholds.maxLineChars);
    if (lines.length > 2) {
      const wrapped = wrapBalanced(cue.text, thresholds.maxLineChars);
      const canFix = validWrap(wrapped);
      items.push({
        id: nextId("r-lines", i),
        cat: "read",
        catLabel: CAT_LABELS.read,
        cueIndex: i,
        timeText,
        desc: `${lines.length} satırlı blok (en fazla 2 satır önerilir)`,
        oldPreview: cue.text,
        nextPreview: canFix ? wrapped : "Satırları elle düzenle",
        auto: canFix,
        fix: canFix ? { kind: "replaceText", newText: wrapped } : undefined,
      });
    } else {
      const maxLen = Math.max(...lines.map((l) => stripTags(l).trim().length));
      if (maxLen > thresholds.maxLineChars) {
        const wrapped = wrapBalanced(cue.text, thresholds.maxLineChars);
        const canFix = validWrap(wrapped);
        items.push({
          id: nextId("r-len", i),
          cat: "read",
          catLabel: CAT_LABELS.read,
          cueIndex: i,
          timeText,
          desc: `Uzun satır (${maxLen} karakter > ${thresholds.maxLineChars})`,
          oldPreview: cue.text,
          nextPreview: canFix ? wrapped : "Satırı elle kısalt veya böl",
          auto: canFix,
          fix: canFix ? { kind: "replaceText", newText: wrapped } : undefined,
        });
      } else if (
        lines.length === 2 && canReflow && lines.every((line) => line.trim().length > 0)
      ) {
        const merged = `${lines[0].trim()} ${lines[1].trim()}`;
        if (stripTags(merged).length <= Math.min(thresholds.maxLineChars, 38)) {
          items.push({
            id: nextId("r-brk", i),
            cat: "read",
            catLabel: CAT_LABELS.read,
            cueIndex: i,
            timeText,
            desc: "Tek satıra sığabilir (isteğe bağlı yerleşim önerisi)",
            oldPreview: cue.text,
            nextPreview: merged,
            auto: false,
            fix: { kind: "replaceText", newText: merged },
          });
        }
      }
    }

    // 3. HEARING IMPAIRED (HI / SDH) & EMPTY / DUPLICATE
    if (!plain) {
      items.push({
        id: nextId("h-empty", i),
        cat: "hi",
        catLabel: CAT_LABELS.hi,
        cueIndex: i,
        timeText,
        desc: "Boş altyazı satırı",
        oldPreview: "(Boş)",
        nextPreview: "(Satırı sil)",
        auto: true,
        fix: { kind: "deleteCue" },
      });
    } else if ((CERTAIN_SIGNATURE_RE.test(plain) || isStandaloneReleaseCredit(plain)) && !plain.startsWith("-") && plain.length <= 140) {
      items.push({
        id: nextId("h-sig", i),
        cat: "hi",
        catLabel: CAT_LABELS.hi,
        cueIndex: i,
        timeText,
        desc: isStandaloneReleaseCredit(plain) ? "Çeviri / düzenleme kredisi" : "Olası çeviri kredisi veya site imzası (inceleyin)",
        oldPreview: plain.slice(0, 64),
        nextPreview: isStandaloneReleaseCredit(plain) ? "(Satırı sil)" : "(İsteğe bağlı sil)",
        auto: isStandaloneReleaseCredit(plain),
        fix: { kind: "deleteCue" },
      });
    } else if (SUSPECT_SIGNATURE_RE.test(plain) && !plain.startsWith("-") && plain.length <= 120) {
      items.push({
        id: nextId("h-sig-maybe", i),
        cat: "hi",
        catLabel: CAT_LABELS.hi,
        cueIndex: i,
        timeText,
        desc: "Olası çevirmen imzası (şüpheli — onayınızla silinir)",
        oldPreview: plain.slice(0, 64),
        nextPreview: "(İsteğe bağlı sil)",
        auto: false,
        fix: { kind: "deleteCue" },
      });
    } else if (i > 0 && stripTags(cues[i - 1].text).trim() === plain && cue.start - cues[i - 1].end < 2000) {
      items.push({
        id: nextId("h-dup", i),
        cat: "hi",
        catLabel: CAT_LABELS.hi,
        cueIndex: i,
        timeText,
        desc: "Önceki satırla aynı metin (tekrar kasıtlı olabilir — inceleyin)",
        oldPreview: plain.slice(0, 56),
        nextPreview: "(İsteğe bağlı sil)",
        auto: false,
        fix: { kind: "deleteCue" },
      });
    } else if (MUSIC_ONLY_RE.test(plain)) {
      items.push({
        id: nextId("h-mus-empty", i),
        cat: "hi",
        catLabel: CAT_LABELS.hi,
        cueIndex: i,
        timeText,
        desc: "Yalnızca müzik simgesi (metinsiz satır)",
        oldPreview: plain,
        nextPreview: "(Satırı sil)",
        auto: true,
        fix: { kind: "deleteCue" },
      });
    } else if (MUSIC_LINE_RE.test(plain)) {
      const hiMusic = isHiMusicCue(plain);
      items.push({
        id: nextId(hiMusic ? "h-mus-hi" : "h-mus-lyric", i),
        cat: "hi",
        catLabel: CAT_LABELS.hi,
        cueIndex: i,
        timeText,
        desc: hiMusic
          ? "İşitme engelli (HI/SDH) müzik betimlemesi"
          : "Şarkı sözü olabilir (müzik simgeli — otomatik silinmez)",
        oldPreview: plain.slice(0, 64),
        nextPreview: hiMusic ? "(Satırı sil)" : "(İsteğe bağlı sil)",
        auto: hiMusic,
        fix: { kind: "deleteCue" },
      });
    } else {
      const hiCleaned = cleanHiText(cue.text);
      if (hiCleaned.reasons.length > 0) {
        if (!hiCleaned.text) {
          items.push({
            id: nextId("h-full", i),
            cat: "hi",
            catLabel: CAT_LABELS.hi,
            cueIndex: i,
            timeText,
            desc: "İşitme engelli betimlemesi veya konuşmacı etiketi dışında metin yok",
            oldPreview: plain.slice(0, 64),
            nextPreview: "(Satırı sil)",
            auto: true,
            fix: { kind: "deleteCue" },
          });
        } else {
          items.push({
            id: nextId("h-part", i),
            cat: "hi",
            catLabel: CAT_LABELS.hi,
            cueIndex: i,
            timeText,
            desc: hiCleaned.reasons.join(" · "),
            oldPreview: cue.text,
            nextPreview: hiCleaned.text,
            auto: true,
            fix: { kind: "replaceText", newText: hiCleaned.text },
          });
        }
      }
    }

    // 4. FORMATTING & PUNCTUATION
    if (MOJIBAKE_RE.test(cue.text)) {
      const repaired = repairMojibake(cue.text);
      if (repaired !== cue.text) {
        items.push({
          id: nextId("f-moj", i),
          cat: "format",
          catLabel: CAT_LABELS.format,
          cueIndex: i,
          timeText,
          desc: "Karakter kodlama (Mojibake) bozukluğu",
          oldPreview: cue.text,
          nextPreview: repaired,
          auto: true,
          fix: { kind: "replaceText", newText: repaired },
        });
      }
    }

    const tagFixed = fixUnclosedHtmlTags(cue.text);
    if (tagFixed) {
      repairedTags.add(i);
      items.push({
        id: nextId("f-tag", i),
        cat: "format",
        catLabel: CAT_LABELS.format,
        cueIndex: i,
        timeText,
        desc: "Kapanmamış biçim etiketi (<i> / <b> / <u> / <font>)",
        oldPreview: cue.text,
        nextPreview: tagFixed,
        auto: true,
        fix: { kind: "replaceText", newText: tagFixed },
      });
    }

    const fmtFixed = cleanFormatting(cue.text);
    if (fmtFixed.text !== cue.text && fmtFixed.text.trim() && fmtFixed.reasons.length > 0) {
      items.push({
        id: nextId("f-ws", i),
        cat: "format",
        catLabel: CAT_LABELS.format,
        cueIndex: i,
        timeText,
        desc: fmtFixed.reasons.join(" · "),
        evidence: fmtFixed.evidence,
        oldPreview: cue.text,
        nextPreview: fmtFixed.text,
        auto: true,
        fix: { kind: "replaceText", newText: fmtFixed.text },
      });
    }

    // 5. SPELLING / CASE (ALL CAPS) — konum etiketli tabela/başlık satırlarını hariç tut
    const letters = plain.replace(/[^A-Za-zÇĞİÖŞÜçğıöşü]/g, "");
    if (
      !hasPositionTag(cue.text) &&
      cuePositionKey(cue.text) === "an2" &&
      letters.length >= 6 &&
      letters === letters.toLocaleUpperCase("tr-TR") &&
      letters !== letters.toLocaleLowerCase("tr-TR")
    ) {
      items.push({
        id: nextId("s-caps", i),
        cat: "spell",
        catLabel: CAT_LABELS.spell,
        cueIndex: i,
        timeText,
        desc: "Tamamı BÜYÜK HARF satır (inceleyin)",
        oldPreview: plain.slice(0, 56),
        nextPreview: "Büyük harf kullanımını incele",
        auto: false,
      });
    }
  }

  // Merge native Rust quality findings not already covered
  for (const q of nativeQuality) {
    const idx = q.hedefSatirlari[0];
    if (!Number.isInteger(idx) || idx < 0 || idx >= cues.length) continue;
    // Timing and readability thresholds are evaluated above using the user's settings.
    let cat: AuditCategory;
    switch (q.tur) {
      case "Zaman çakışması":
      case "Yetersiz boşluk":
      case "Çok kısa gösterim":
      case "Hızlı okuma":
      case "Uzun satır":
        continue;
      case "Sıra dışı zaman":
        cat = "timing";
        break;
      case "Tekrarlanan metin":
        if (items.some((item) => item.cueIndex === idx && item.id.startsWith("h-dup-"))) continue;
        cat = "hi";
        break;
      case "Biçimlendirme etiketi":
        if (repairedTags.has(idx)) continue;
        cat = "format";
        break;
      default:
        continue;
    }
    items.push({
      id: nextId("nq", idx),
      cat,
      catLabel: CAT_LABELS[cat],
      cueIndex: idx,
      timeText: formatTimestampMs(q.baslangicMs),
      desc: `${q.tur} · ${q.aciklama}`,
      oldPreview: `${formatTimestampMs(q.baslangicMs)} – ${formatTimestampMs(q.bitisMs)}`,
      nextPreview: "Satırı incele",
      auto: false,
    });
  }

  // Merge native Rust Turkish dictionary / TDK proposals
  for (const p of turkishProposals) {
    if (!Number.isInteger(p.cue) || p.cue < 0 || p.cue >= cues.length) continue;
    const cue = cues[p.cue];
    const range = verifiedProposalRange(cue.text, p);
    const unlocatedReview = p.start === -1 && p.end === -1 && p.phrase && cue.text.includes(p.phrase);
    if (!range && !unlocatedReview) continue;
    const accepted = p.decision === "Otomatik" || p.decision === "Kabul";
    const replacement = p.replacement || (p.choices.length === 1 ? p.choices[0] : "");
    const newText = range && replacement && replacement !== p.phrase
      ? cue.text.slice(0, range[0]) + replacement + cue.text.slice(range[1])
      : undefined;
    const validFix = newText !== undefined && newText !== cue.text && Boolean(newText.trim());
    const choices = p.choices.filter((choice) => choice && choice !== p.phrase);
    if (replacement === p.phrase && !choices.length) continue;
    items.push({
      id: nextId("tdk", p.cue),
      cat: "spell",
      catLabel: CAT_LABELS.spell,
      cueIndex: p.cue,
      timeText: formatTimestampMs(cue.start),
      desc: `TDK · ${p.category}`,
      oldPreview: p.phrase,
      nextPreview: validFix ? replacement : choices.length ? `Bağlama göre incele: ${choices.join(" / ")}` : "Satırı elle incele",
      auto: validFix && accepted,
      fix: validFix ? { kind: "replaceText", newText } : undefined,
    });
  }

  items.sort((a, b) => a.cueIndex - b.cueIndex);
  return items.map((item) => ({ ...item, sourceCue: cues[item.cueIndex] }));
}

export function applyAuditFixesToCues(
  cues: SubtitleCue[],
  selectedItems: AuditItem[],
): {
  nextCues: SubtitleCue[];
  appliedCount: number;
  deletedCount: number;
  changes: { cueIndex: number; before: SubtitleCue; after: SubtitleCue | null }[];
} {
  const next = cues.slice();
  const toDelete = new Set<number>();
  const inserted = new Map<number, SubtitleCue[]>();
  let appliedCount = 0;
  const textEdits = new Map<number, { start: number; end: number; replacement: string }[]>();

  for (const item of selectedItems) {
    if (!item.fix) continue;
    const idx = item.cueIndex;
    if (idx < 0 || idx >= next.length || toDelete.has(idx)) continue;
    const original = cues[idx];
    if (item.sourceCue && (item.sourceCue.text !== original.text || item.sourceCue.start !== original.start || item.sourceCue.end !== original.end)) continue;
    if (item.fix.kind === "replaceBlock" && item.fix.replacementCues?.length && item.fix.removeCount) {
      const replacements = item.fix.replacementCues;
      next[idx] = replacements[0];
      inserted.set(idx, replacements.slice(1));
      for (let offset = 1; offset < item.fix.removeCount && idx + offset < next.length; offset++) toDelete.add(idx + offset);
      appliedCount++;
    } else if (item.fix.kind === "deleteCue") {
      if (next.length - toDelete.size > 1) {
        toDelete.add(idx);
        appliedCount += 1;
      }
    } else if (item.fix.kind === "setTimes" && item.fix.newStart !== undefined && item.fix.newEnd !== undefined) {
      if (item.fix.newEnd > item.fix.newStart && (next[idx].start !== item.fix.newStart || next[idx].end !== item.fix.newEnd)) {
        next[idx] = { ...next[idx], start: item.fix.newStart, end: item.fix.newEnd };
        appliedCount += 1;
      }
    } else if (item.fix.kind === "replaceText" && item.fix.newText !== undefined) {
      const target = item.fix.newText;
      if (!target.trim() || target === original.text) continue;
      // Each suggestion was calculated from the original cue. Combine only independent
      // edit ranges; conflicting suggestions remain for the next audit instead of silently undoing earlier changes.
      let start = 0;
      while (start < original.text.length && start < target.length && original.text[start] === target[start]) start++;
      let end = original.text.length;
      let targetEnd = target.length;
      while (end > start && targetEnd > start && original.text[end - 1] === target[targetEnd - 1]) { end--; targetEnd--; }
      const edits = textEdits.get(idx) ?? [];
      if (edits.some((edit) => (start === edit.start) || (start < edit.end && edit.start < end))) continue;
      edits.push({ start, end, replacement: target.slice(start, targetEnd) });
      textEdits.set(idx, edits);
      let combined = original.text;
      for (const edit of [...edits].sort((a, b) => b.start - a.start)) {
        combined = combined.slice(0, edit.start) + edit.replacement + combined.slice(edit.end);
      }
      if (combined !== next[idx].text && combined.trim()) {
        next[idx] = { ...next[idx], text: combined };
        appliedCount += 1;
      }
    }
  }

  const finalCues = next.flatMap((cue, i) => toDelete.has(i) ? [] : [cue, ...(inserted.get(i) ?? [])]);
  const changes = cues.flatMap((before, cueIndex) => {
    const after = toDelete.has(cueIndex) ? null : next[cueIndex];
    if (after && before.start === after.start && before.end === after.end && before.text === after.text) return [];
    return [{ cueIndex, before, after }];
  });
  return { nextCues: finalCues, appliedCount, deletedCount: toDelete.size, changes };
}
