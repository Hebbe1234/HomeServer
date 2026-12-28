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

/** Search box, type switch and genre chips. */
export function MediaFilters({ query, onQuery, type, onType, genres, genre, onGenre }: Props) {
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
      </div>
      {genres.length > 0 && (
        <div className="media-chips" role="group" aria-label="Genre">
          {genres.map((g) => (
            <button key={g} type="button" className="media-chip" aria-pressed={genre === g} onClick={() => onGenre(genre === g ? null : g)}>
              {g}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
