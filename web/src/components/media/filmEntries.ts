// One shape for every film from Letterboxd and the streaming radar, so they all look like library titles.
import type { WatchLink, Film, Films, WatchlistFilm } from "../../api/films";
import type { Series } from "../../api/series";
import type { StreamingFilm } from "../../api/streaming";
import { formatDate, formatDayMonth, stars } from "../../format";

/** The hub's own words (src/homeserver/api/streaming.py), for where its answer is not at hand. */
export const STREAMING_ATTRIBUTION =
  "Streaming data from JustWatch, via TMDB. This product uses TMDB and the TMDB APIs " +
  "but is not endorsed, certified, or otherwise approved by TMDB.";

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
  /** Says where to watch, from JustWatch via TMDB, which must be credited. */
  radar?: boolean;
  /** A series: its poster and details come from TMDB's series side. */
  series?: boolean;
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
      radar: true,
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
    radar: true,
    watch: f.watch,
    key: f.link,
    line: f.services.join(", "),
    details: [`${f.services.join(", ")} · since ${formatDayMonth(f.available_since)}`],
  }));
}

const SERIES_ROWS = [
  ["watching", "Watching"],
  ["plantowatch", "Series watchlist"],
  ["completed", "Series watched"],
  ["hold", "On hold"],
  ["dropped", "Dropped"],
] as const;

function seriesEntry(s: Series): FilmEntry {
  const rating = s.rating != null ? `★ ${s.rating}/10` : null;
  // Short: the line under a poster is cut after two rows.
  const seen =
    s.watched_episodes && s.total_episodes
      ? s.watched_episodes >= s.total_episodes
        ? "all seen"
        : `${s.watched_episodes}/${s.total_episodes} seen`
      : null;
  const line = [rating, seen].filter(Boolean).join(" · ");
  const tmdbId = s.tmdb_id != null ? Number(s.tmdb_id) : null;
  return {
    key: `series|${s.title}|${s.year}`,
    title: s.title,
    year: s.year,
    link: s.imdb_id ? `https://www.imdb.com/title/${s.imdb_id}/` : "",
    tmdbId,
    line,
    details: line ? [line] : [],
    canAdd: false,
    genres: [],
    series: true,
  };
}

/** The series lists as rows, last watched first; empty lists are left out. */
export function seriesRows(series: Series[]): { title: string; entries: FilmEntry[] }[] {
  const newest = [...series].sort((a, b) => (b.last_watched_at ?? "").localeCompare(a.last_watched_at ?? ""));
  return SERIES_ROWS.map(([status, title]) => ({
    title,
    entries: newest.filter((s) => s.status === status).map(seriesEntry),
  })).filter((row) => row.entries.length > 0);
}
