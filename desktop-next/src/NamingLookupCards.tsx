import type { NamingOnlineInfo, TmdbNamingMatch } from "./services/native";

interface NamingLookupCardsProps {
  visibleOnline?: { id: string; source: string; result: NamingOnlineInfo };
  visibleTmdb?: { id: string; source: string; rows: TmdbNamingMatch[] };
  pending: boolean;
  onCloseOnline: () => void;
  onCloseTmdb: () => void;
  onSelectOnlineCandidate: (source: string, showId: number) => void;
  onSelectTmdbCandidate: (source: string, row: TmdbNamingMatch) => void;
}

export default function NamingLookupCards({
  visibleOnline,
  visibleTmdb,
  pending,
  onCloseOnline,
  onCloseTmdb,
  onSelectOnlineCandidate,
  onSelectTmdbCandidate,
}: NamingLookupCardsProps) {
  return (
    <>
      {visibleOnline && (
        <section className="release-data-panel naming-lookup-card" aria-label="Çevrimiçi arama sonucu">
          <div className="naming-lookup-head">
            <strong>{visibleOnline.source}</strong>
            <button type="button" onClick={onCloseOnline}>Kapat</button>
          </div>
          <div className="naming-lookup-row">
            {visibleOnline.result.matchedTitle && <span>{visibleOnline.result.matchedTitle}</span>}
            {visibleOnline.result.episodeName && <span>Bölüm adı · {visibleOnline.result.episodeName}</span>}
          </div>
          <div className="naming-lookup-meta">
            <span>TVmaze · {visibleOnline.result.tvmazeStatus || "Sonuç bulunamadı"}</span>
            <span>IMDb (OMDb) · {visibleOnline.result.imdbRating || visibleOnline.result.imdbStatus || "Sonuç bulunamadı"}</span>
          </div>
          {Boolean(visibleOnline.result.candidates?.length) && (
            <ul className="naming-candidate-list">
              {visibleOnline.result.candidates?.map((candidate) => (
                <li key={candidate.id}>
                  <button type="button" disabled={pending}
                    onClick={() => onSelectOnlineCandidate(visibleOnline.source, candidate.id)}>
                    {candidate.name}{candidate.premiered ? ` (${candidate.premiered.slice(0, 4)})` : ""}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {visibleTmdb && (
        <section className="release-data-panel naming-lookup-card" aria-label="TMDB arama sonucu">
          <div className="naming-lookup-head">
            <strong>TMDB · {visibleTmdb.source}</strong>
            <button type="button" onClick={onCloseTmdb}>Kapat</button>
          </div>
          {visibleTmdb.rows.length === 0 ? (
            <p>TMDB’de sonuç bulunamadı.</p>
          ) : (
            <ul className="naming-candidate-list">
              {visibleTmdb.rows.map((row) => (
                <li key={row.id}>
                  <span>
                    {row.title}{row.year && ` (${row.year})`}
                    {row.originalTitle && row.originalTitle !== row.title && ` · ${row.originalTitle}`}
                  </span>{" "}
                  <button type="button" disabled={pending}
                    aria-label={`TMDB adayını hedefe aktar: ${row.title}`}
                    onClick={() => onSelectTmdbCandidate(visibleTmdb.source, row)}>
                    Hedefe aktar
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </>
  );
}
