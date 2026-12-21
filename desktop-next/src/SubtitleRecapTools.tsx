import { FeedbackNotice } from "./FeedbackNotice";
import { useState } from "react";
import { applySubtitleRecapBatch, previewSubtitleRecapBatch, type SubtitleCue } from "./services/native";

const phrases = [
  ["Daha önce…", "daha önce", false],
  ["Önceki bölümlerinde…", "önceki bölümlerinde", true],
  ["Önceki bölümünde…", "önceki bölümünde", true],
  ["Önceki sezonunda…", "önceki sezonunda", true],
  ["Geçen sezon…", "geçen sezon", false],
  ["Geçen bölüm…", "geçen bölüm", false],
  ["Şimdiye kadar…", "şimdiye kadar", false],
  ["Hikâyesinde şimdiye kadar…", "hikâyesinde şimdiye kadar", true],
] as const;

const vowels = "aeıioöuü";
const spokenEndings: Record<string, [string, string]> = {
  home: ["o", "m"], bad: ["e", "d"], show: ["o", "v"], way: ["e", "y"],
  house: ["a", "s"], time: ["a", "m"], life: ["a", "f"], world: ["ö", "d"],
  love: ["a", "v"], night: ["a", "t"],
};

function recapText(filename: string, selected: number, current: string) {
  const stem = filename.split(/[\\/]/).pop()?.replace(/\.[^.]+$/, "") ?? "";
  const episode = /(?:^|[ ._-])S\d{1,2}[ ._-]*E\d{1,3}(?=$|[ ._-])/i.exec(stem);
  const title = episode ? stem.slice(0, episode.index).replace(/[._-]+/g, " ").trim() : "";
  const word = title.match(/[A-Za-zÇĞİIÖŞÜçğıöşü]+/g)?.pop()?.toLowerCase().replace("i̇", "i");
  if (!title || title.length > 80 || !word) return undefined;
  const lastVowel = word.split("").reverse().find((letter) => vowels.includes(letter));
  if (!lastVowel) return undefined;
  const [vowel, ending] = Object.prototype.hasOwnProperty.call(spokenEndings, word) ? spokenEndings[word] : [lastVowel, word.slice(-1)];
  const front = !"aıou".includes(vowel);
  const rounded = "oöuü".includes(vowel);
  const plain = current.replace(/<[^>]*>/g, "").toLocaleLowerCase("tr");
  const detected = [7, 1, 2, 3, 4, 5, 6, 0].find((index) => plain.includes(phrases[index][1])) ?? 0;
  const [, phrase, genitive] = phrases[selected < 0 ? detected : selected];
  const suffix = genitive
    ? (vowels.includes(ending) ? "n" : "") + (rounded ? front ? "ü" : "u" : front ? "i" : "ı") + "n"
    : ("çfhkpsşt".includes(ending) ? "t" : "d") + (front ? "e" : "a");
  return `<i>${title}'${suffix} ${phrase}...</i>`;
}

const standaloneRecap = /^(?:(?:.{1,65}?['’](?:da|de|ta|te|nın|nin|nun|nün|ın|in|un|ün)\s+)?(?:daha önce(?:ki bölümlerde)?|önceki bölümler(?:de|inde)|önceki bölümünde|önceki sezonunda|geçen sezon|geçen bölüm|şimdiye kadar|hikâyesinde şimdiye kadar))\.{0,3}$/iu;

export default function SubtitleRecapTools({ filename, cues, selected, disabled, onChange, forceOpen, onActivate }: {
  filename: string;
  cues: SubtitleCue[];
  selected: number;
  disabled: boolean;
  onChange: (cues: SubtitleCue[], selected: number) => void;
  forceOpen?: boolean;
  onActivate?: () => void;
}) {
  const [automatic, setAutomatic] = useState(true);
  const [phrase, setPhrase] = useState(-1);
  const [manual, setManual] = useState("");
  const [message, setMessage] = useState("");
  const [matches, setMatches] = useState<{ source: SubtitleCue[]; changes: { index: number; text: string }[] }>();
  const [batchBusy, setBatchBusy] = useState(false);
  const [batch, setBatch] = useState<{ id: number; files: {
    index: number; name: string; changes: { index: number; text: string }[];
  }[] }>();
  const [outputs, setOutputs] = useState<Awaited<ReturnType<typeof applySubtitleRecapBatch>>>();
  const blocked = disabled || batchBusy;
  const active = cues[selected];
  const proposed = automatic ? recapText(filename, phrase, active?.text ?? "") : manual.trim();
  const valid = Boolean(proposed && !/[\r\n]|-->/.test(proposed));
  const visible = matches?.source === cues ? matches.changes : [];
  const resetPreview = () => { setMatches(undefined); setBatch(undefined); setOutputs(undefined); setMessage(""); };

  function findChanges(name: string, input: SubtitleCue[]) {
    return input.flatMap((cue, index) => {
      const plain = cue.text.replace(/<[^>]*>|\{\\an[1-9]\}/g, "").trim();
      if (cue.start > 180_000 || plain.length > 110 || /[\r\n]/.test(plain) || !standaloneRecap.test(plain)) return [];
      const text = automatic ? recapText(name, phrase, cue.text) : proposed;
      return text && text !== cue.text ? [{ index, text }] : [];
    });
  }

  function previewMatches() {
    const changes = findChanges(filename, cues);
    setMatches({ source: cues, changes });
    setMessage(changes.length ? "" : "İlk üç dakikada değiştirilecek giriş satırı bulunamadı.");
  }

  function batchError(error: unknown) {
    if (typeof error === "object" && error !== null && "code" in error && error.code === "cancelled") return;
    setMessage(typeof error === "object" && error !== null && "message" in error
      ? String(error.message) : "SRT eşleştirme işlemi tamamlanamadı.");
  }

  async function previewBatch() {
    resetPreview();
    setBatchBusy(true);
    try {
      const selected = await previewSubtitleRecapBatch();
      const files = selected.files.map(({ name, cues }, index) => ({
        name, index, changes: findChanges(name, cues),
      })).filter(({ changes }) => changes.length > 0);
      if (files.length) setBatch({ id: selected.id, files });
      else setMessage("Seçilen SRT dosyalarında değiştirilecek giriş satırı bulunamadı.");
    } catch (error) {
      batchError(error);
    } finally {
      setBatchBusy(false);
    }
  }

  async function publishBatch() {
    if (!batch || blocked) return;
    setBatchBusy(true);
    setBatch(undefined);
    try {
      setOutputs(await applySubtitleRecapBatch(batch.id, batch.files.map(({ index, changes }) => ({ index, changes }))));
    } catch (error) {
      batchError(error);
    } finally {
      setBatchBusy(false);
    }
  }

  return <details className={forceOpen !== undefined ? `studio-aux-pane${forceOpen ? " is-active" : ""}` : "dev-panel"} open={forceOpen}>
    <summary onClick={onActivate}>Önceki bölüm araçları</summary>
    <div className="action-row studio-recap-row">
      <label className="studio-recap-check"><input type="checkbox" checked={automatic} disabled={blocked}
        onChange={(event) => { setAutomatic(event.target.checked); resetPreview(); }} /> Dizi adını dosyadan al</label>
      {automatic ? <label className="studio-recap-field"><span>Önceki bölüm ifadesi</span>
        <select value={phrase} disabled={blocked} onChange={(event) => { setPhrase(Number(event.target.value)); resetPreview(); }}>
          <option value={-1}>Otomatik · mevcut ifadeyi koru</option>
          {phrases.map(([label], index) => <option key={label} value={index}>{label}</option>)}
        </select>
      </label> : <label className="studio-recap-field"><span>Özel tek satırlık ifade</span>
        <input value={manual} maxLength={240} disabled={blocked}
          onChange={(event) => { setManual(event.target.value); resetPreview(); }} />
      </label>}
    </div>
    {valid ? <p aria-label="Önceki bölüm önizlemesi">{proposed}</p> :
      automatic && <p>Dizi adı için S01E01 biçiminde bölüm numarası içeren bir dosya adı gerekli.</p>}
    <div className="action-row">
      <button type="button" className="release-primary" disabled={blocked || !active || !valid} onClick={() => {
        if (!proposed) return;
        resetPreview();
        onChange(cues.map((cue, index) => index === selected ? { ...cue, text: proposed } : cue), selected);
      }}>Bu satıra uygula</button>
      <button type="button" disabled={blocked || !valid} onClick={previewMatches}>Açık dosyada eşleşmeleri göster</button>
      <button type="button" disabled={blocked || (!automatic && !valid)}
        onClick={() => void previewBatch()}>Birden fazla SRT’de eşleştir</button>
    </div>
    {visible.length > 0 && <>
      <ul>{visible.map(({ index, text }) => <li key={index}>Satır {index + 1} · {text}</li>)}</ul>
      <button type="button" disabled={blocked} onClick={() => {
        const replacements = new Map(visible.map(({ index, text }) => [index, text]));
        onChange(cues.map((cue, index) => replacements.has(index) ? { ...cue, text: replacements.get(index)! } : cue), selected);
        resetPreview();
      }}>Eşleşen satırları uygula</button>
    </>}
    {batch && <section aria-label="Birden fazla SRT eşleştirme önizlemesi">
      <ul>{batch.files.map(({ index, name, changes }) => <li key={index}>{name}
        <ul>{changes.map((change) => <li key={change.index}>Satır {change.index + 1} · {change.text}</li>)}</ul>
      </li>)}</ul>
      <button type="button" disabled={blocked} onClick={() => void publishBatch()}>Onayla ve SRT kopyalarını kaydet</button>
      <button type="button" disabled={blocked} onClick={() => setBatch(undefined)}>Toplu önizlemeyi kapat</button>
    </section>}
    {outputs && <ul aria-label="SRT kopyalama sonuçları">{outputs.map(({ source, output, error }, index) =>
      <li key={index}>{source} · {output ?? error}</li>)}</ul>}
    {message && <FeedbackNotice role="status">{message}</FeedbackNotice>}
  </details>;
}
