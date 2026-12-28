import { useId, useState } from "react";

export type TypeFilter = "all" | "movie" | "series";

interface Props {
  query: string;
  onQuery: (q: string) => void;
  type: TypeFilter;
  onType: (t: TypeFilter) => void;
  genres: string[];
  genre: string | null;
  onGenre: (g: string | null) => void;
}

const TYPES: { id: TypeFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "movie", label: "Movies" },
  { id: "series", label: "Series" },
];

/** Search box, type switch and a Genre button that opens the genre chips. */
export function MediaFilters({ query, onQuery, type, onType, genres, genre, onGenre }: Props) {
  const [open, setOpen] = useState(false);
  const genresId = useId();
  return (
    <div className="media-filters">
      <input
        type="search"
        className="media-search"
        aria-label="Search media"
        placeholder="Search titles"
        value={query}
        onChange={(e) => onQuery(e.target.value)}
      />
      <div className="media-chips" role="group" aria-label="Type">
        {TYPES.map((t) => (
          <button key={t.id} type="button" className="media-chip" aria-pressed={type === t.id} onClick={() => onType(t.id)}>
            {t.label}
          </button>
        ))}
        {genres.length > 0 && (
          <button
            type="button"
            className="media-chip"
            aria-pressed={genre !== null}
            aria-expanded={open}
            aria-controls={genresId}
            onClick={() => setOpen(!open)}
          >
            {genre === null ? "Genre" : `Genre: ${genre}`}
            <svg className="media-chip-chevron" viewBox="0 0 12 8" width="12" height="8" aria-hidden="true">
              <path d="M1 1.5 6 6.5 11 1.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        )}
      </div>
      {genres.length > 0 && (
        <div id={genresId} className="media-chips" role="group" aria-label="Genre" hidden={!open}>
          {genres.map((g) => (
            <button
              key={g}
              type="button"
              className="media-chip"
              aria-pressed={genre === g}
              onClick={() => {
                onGenre(genre === g ? null : g);
                setOpen(false);
              }}
            >
              {g}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
