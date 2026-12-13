import { FeedbackNotice } from "./FeedbackNotice";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { lookupDevelopmentArchive, selectDevelopmentShow } from "./services/native";
import type { ArchiveMediaGroup, ProviderSummary } from "./types/contracts";

export default function DevelopmentProviders({ selection }: { selection?: ArchiveMediaGroup }) {
  const [title, setTitle] = useState("");
  const [year, setYear] = useState("");
  const [series, setSeries] = useState(true);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<ProviderSummary>();
  const [error, setError] = useState("");
  const titleInput = useRef<HTMLInputElement>(null);
  const generation = useRef(0);

  useEffect(() => {
    if (!selection) return;
    generation.current += 1;
    setTitle(selection.title);
    setYear(selection.year);
    setSeries(selection.series);
    setPending(false);
    setResult(undefined);
    setError("");
    titleInput.current?.focus();
  }, [selection]);

  async function lookup(showId?: number) {
    const id = ++generation.current;
    setPending(true);
    setError("");
    setResult(undefined);
    try {
      if (showId !== undefined) await selectDevelopmentShow(title, year, showId);
      if (id !== generation.current) return;
      const response = await lookupDevelopmentArchive(title, year, series);
      if (id === generation.current) setResult(response);
    } catch (error) {
      if (id === generation.current) {
        setError(typeof error === "object" && error !== null && "message" in error
          ? String(error.message)
          : "Arşiv bilgileri alınamadı.");
      }
    } finally {
      if (id === generation.current) setPending(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void lookup();
  }

  return (
    <section className="naming-preview" aria-labelledby="provider-preview-title">
      <h2 id="provider-preview-title">Arşiv bilgileri</h2>
      <form onSubmit={submit}>
        <label>
          Dizi veya film adı
          <input ref={titleInput} required maxLength={512} value={title} disabled={pending}
            onChange={(event) => { setTitle(event.target.value); setResult(undefined); }} />
        </label>
        <label>
          Yayın yılı (isteğe bağlı)
          <input inputMode="numeric" pattern="[0-9]{4}" maxLength={4} value={year} disabled={pending}
            onChange={(event) => { setYear(event.target.value); setResult(undefined); }} />
        </label>
        <label>
          Yapım türü
          <select value={series ? "series" : "movie"} disabled={pending}
            onChange={(event) => { setSeries(event.target.value === "series"); setResult(undefined); }}>
            <option value="series">Dizi</option>
            <option value="movie">Film</option>
          </select>
        </label>
        <button type="submit" disabled={pending}>Arşiv bilgilerini ara</button>
      </form>
      <FeedbackNotice role="status">
        {pending ? "Arşiv bilgileri alınıyor…" : error || result?.tvmazeStatus}
      </FeedbackNotice>
      {result && (
        <>
          {result.matchedTitle && <p>{result.matchedTitle} · {result.episodes} kayıtlı bölüm</p>}
          {result.coverage && (
            <>
              <p>{result.coverage.expected > 0
                ? "Arşivde " + (result.coverage.expected - result.coverage.missingCount) + "/" + result.coverage.expected + " yayınlanmış bölüm var."
                : "Yayınlanmış bölüm verisi yok."}</p>
              {result.coverage.missingCount > 0 && (
                <p>{result.coverage.missingCount} eksik bölüm · {result.coverage.missing.join(", ")}
                  {result.coverage.missingCount > result.coverage.missing.length && "…"}
                </p>
              )}
            </>
          )}
          {result.imdbStatus && <p>IMDb · {result.imdbRating || result.imdbStatus}</p>}
          {result.warnings > 0 && <p>Bazı çevrimiçi bilgiler alınamadı.</p>}
          {result.candidates.length > 0 && (
            <ul className="provider-candidates" aria-label="TVmaze eşleşmeleri">
              {result.candidates.map((candidate) => (
                <li key={candidate.id}>
                  <button type="button" onClick={() => void lookup(candidate.id)}>
                    {candidate.name}{candidate.premiered ? " · " + candidate.premiered : ""}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
