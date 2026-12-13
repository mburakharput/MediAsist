import { expect, it } from "vitest";
import { applyAuditFixesToCues, auditTextPreview, DEFAULT_AUDIT_THRESHOLDS, runUnifiedSubtitleAudit } from "./subtitleAudit";
import type { NativeTurkishProposalDto, SubtitleCue } from "./services/native";

const cue = (text: string): SubtitleCue => ({ start: 1000, end: 4000, text });
const audit = (text: string, proposals: NativeTurkishProposalDto[] = []) =>
  runUnifiedSubtitleAudit([cue(text)], DEFAULT_AUDIT_THRESHOLDS, [], proposals);
const format = (text: string) => audit(text).filter((item) => item.cat === "format");
const original = "Psikopatlar. Barikat kurmuşlar. Sıkı tutun.";

it("does not report edge spaces for the user's clean sentence", () => {
  expect(format(original)).toEqual([]);
  expect(format("Psikopatlar.\nBarikat kurmuşlar. Sıkı tutun.")).toEqual([]);
  expect(format(`<i>${original}</i>`)).toEqual([]);
});

it("shows evidence and fixes only actual whitespace on the correct physical line", () => {
  const raw = "Psikopatlar. \n\tBarikat kurmuşlar. Sıkı tutun.";
  const items = format(raw);
  expect(items.length).toBe(1);
  expect(items[0].desc).toBe("Satır başı veya sonundaki boşluğu kaldır");
  expect(items[0].evidence?.includes("1. metin satırı: 1")).toBe(true);
  expect(items[0].evidence?.includes("2. metin satırı: 1")).toBe(true);
  expect(items[0].fix?.newText).toBe("Psikopatlar.\nBarikat kurmuşlar. Sıkı tutun.");
  expect(auditTextPreview(raw)).toBe("Psikopatlar.·↵\n⇥Barikat·kurmuşlar.·Sıkı·tutun.");
  expect(format(items[0].fix!.newText!)).toEqual([]);
});

it("distinguishes punctuation, duplicate spaces and dialogue dash from edge spaces", () => {
  expect(format("Dur  lütfen !")[0].desc).toBe("Noktalama işaretinden önceki boşluğu kaldır · Fazla boşluğu teke indir");
  expect(format("-Selam.")[0].desc).toBe("Diyalog tiresinden sonra boşluk ekle");
  expect(format('<font color="red  blue">Bekle...</font>')).toEqual([]);
  expect(format("-5 derece.")).toEqual([]);
  expect(format("https://site.test/a--b")).toEqual([]);
});

it("does not automatically rewrite deliberate line layout or impossible length corrections", () => {
  const short = audit("Önce bozup\nsonra tamir edebilirdin.").find((item) => item.id.startsWith("r-brk-"));
  expect(short?.auto).toBe(false);
  expect(short?.fix?.newText).toBe("Önce bozup sonra tamir edebilirdin.");
  expect(audit("– Merhaba.\n– Nasılsın?").some((item) => item.id.startsWith("r-brk-"))).toBe(false);
  expect(audit("a".repeat(90)).find((item) => item.id.startsWith("r-len-"))?.fix).toBe(undefined);
  expect(audit("<i>" + "uzun ".repeat(20) + "</i>").find((item) => item.id.startsWith("r-len-"))?.auto).toBe(false);
});

function proposal(text: string, phrase: string, replacement: string, decision = "Otomatik"): NativeTurkishProposalDto {
  const start = text.indexOf(phrase);
  return { index: 0, cue: 0, category: "Şapkalı harf", phrase, choices: [replacement], replacement,
    start: new TextEncoder().encode(text.slice(0, start)).length,
    end: new TextEncoder().encode(text.slice(0, start + phrase.length)).length, decision, note: "" };
}

it("matches native UTF-8 byte ranges after Turkish letters and emoji, never arbitrary UTF-16 positions", () => {
  const text = "Şu 😊 söz pekala.";
  const p = proposal(text, "pekala", "pekâlâ");
  const found = audit(text, [p]).find((item) => item.id.startsWith("tdk-"));
  expect(found?.auto).toBe(true);
  expect(found?.fix?.newText).toBe("Şu 😊 söz pekâlâ.");
  expect(audit(text, [{ ...p, start: 1 }]).some((item) => item.id.startsWith("tdk-"))).toBe(false);
  expect(audit(text, [{ ...p, phrase: "tabii" }]).some((item) => item.id.startsWith("tdk-"))).toBe(false);
});

it("keeps context-dependent dictionary suggestions manual and does not guess among choices", () => {
  const text = "Benim halam burada.";
  const p = { ...proposal(text, "halam", "", "Beklet"), choices: ["hâlam", "halâm"] };
  const item = audit(text, [p]).find((row) => row.id.startsWith("tdk-"));
  expect(item?.auto).toBe(false);
  expect(item?.fix).toBe(undefined);
  expect(item?.nextPreview.includes("hâlam / halâm")).toBe(true);
});

it("does not apply stale findings or count a no-op as a correction", () => {
  const item = format(" Selam.")[0];
  const edited = [cue("Başka metin.")];
  expect(applyAuditFixesToCues(edited, [item]).nextCues).toEqual(edited);
  expect(applyAuditFixesToCues(edited, [item]).appliedCount).toBe(0);
  expect(applyAuditFixesToCues([cue(" Selam.")], [{ ...item, fix: { kind: "replaceText", newText: " Selam." } }]).appliedCount).toBe(0);
});

it("combines independent text fixes without undoing the first correction", () => {
  const text = " Şu pekala.";
  const items = audit(text, [proposal(text, "pekala", "pekâlâ")]).filter((item) => item.auto && item.fix?.kind === "replaceText");
  const result = applyAuditFixesToCues([cue(text)], items);
  expect(result.nextCues[0].text).toBe("Şu pekâlâ.");
  expect(result.appliedCount).toBe(2);
});

it("does not default-select ambiguous repeated speech or spoken website addresses", () => {
  const rows = [cue("Hayır!"), { start: 4100, end: 6000, text: "Hayır!" }];
  const duplicate = runUnifiedSubtitleAudit(rows, DEFAULT_AUDIT_THRESHOLDS, [], []).find((item) => item.id.startsWith("h-dup-"));
  expect(duplicate?.auto).toBe(false);
  expect(audit("Adres https://site.test burada.").find((item) => item.id.startsWith("h-sig-"))?.auto).toBe(false);
});
