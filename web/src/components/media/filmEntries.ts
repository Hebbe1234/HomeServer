// One shape for every film from Letterboxd and the streaming radar, so they all look like library titles.
import type { WatchLink, Film, Films, WatchlistFilm } from "../../api/films";
import type { StreamingFilm } from "../../api/streaming";
import { formatDate, formatDayMonth, stars } from "../../format";

export interface FilmEntry {
  key: string;
  title: string;
  year: number | null;
  link: string;
  tmdbId: number | null;
  /** The line under the poster. */
  line: string;
  /** The lines in the detail sheet. */
  details: string[];
  /** True for a watchlist film with nowhere to watch it, when Radarr is set up. */
  canAdd: boolean;
  /** Links to the services carrying it. */
  watch?: WatchLink[] | undefined;
  /** Empty when unknown (the radar has genres for watchlist films only). */
  genres: string[];
}

/** The hub can list one watch twice; keep the first of identical (link, title, watched) entries. */
export function dedupeFilms(films: Film[]): Film[] {
  const seen = new Set<string>();
  return films.filter((f) => {
    const key = `${f.link}|${f.title}|${f.watched}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function whereToWatch(f: WatchlistFilm): string {
  const mine = [...(f.on_shelf ? ["On your shelf"] : []), ...f.services];
  if (mine.length > 0) return mine.join(" · ");
  if (!f.checked) return "Not checked on streaming";
  const elsewhere = f.other_services.length > 0 ? ` · elsewhere: ${f.other_services.join(", ")}` : "";
  return `Not on your services${elsewhere}`;
}

const base = (f: { title: string; year: number | null; link: string; tmdb_id?: number | null; genres?: string[] }) => ({
  title: f.title,
  year: f.year,
  link: f.link,
  tmdbId: f.tmdb_id ?? null,
  canAdd: false,
  genres: f.genres ?? [],
});

export function watchlistEntries(films: Films): FilmEntry[] {
  return (films.watchlist ?? []).map((f) => {
    const where = whereToWatch(f);
    return {
      ...base(f),
      watch: f.watch,
      key: f.link || f.title,
      line: where,
      details: f.in_radarr && !f.on_shelf ? [where, "In Radarr"] : [where],
      canAdd: films.can_add === true && !f.on_shelf && f.services.length === 0 && !f.in_radarr && f.link !== "",
    };
  });
}

export function diaryEntries(films: Films): FilmEntry[] {
  return dedupeFilms(films.films).map((f) => {
    const day = `${formatDate(f.watched).weekdayShort} ${formatDayMonth(f.watched)}`;
    const line = [f.rating != null ? stars(f.rating) : null, day, f.rewatch ? "Rewatch" : null]
      .filter(Boolean)
      .join(" · ");
    return { ...base(f), key: `${f.link}|${f.title}|${f.watched}`, line, details: [`Watched ${line}`] };
  });
}

export function streamingEntries(films: StreamingFilm[]): FilmEntry[] {
  return films.map((f) => ({
    ...base(f),
    watch: f.watch,
    key: f.link,
    line: f.services.join(", "),
    details: [`${f.services.join(", ")} · since ${formatDayMonth(f.available_since)}`],
  }));
}
