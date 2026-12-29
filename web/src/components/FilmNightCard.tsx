import type { ContrarianPick } from "../api/contrarian";
import type { FilmNight } from "../api/filmNight";
import type { StreamingNow } from "../api/streaming";
import { contrarianLine } from "./ContrarianCard";
import { InfoNote } from "./InfoNote";

interface Props {
  filmNight: FilmNight | null;
  streaming?: StreamingNow | null;
  contrarian?: ContrarianPick | null;
  now: Date;
}

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** Thursday to Saturday, local time: when a film night is being planned. */
export function isFilmNightDay(now: Date): boolean {
  const day = now.getDay();
  return day >= 4 && day <= 6;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** The unseen cinema match with a showtime and the shelf suggestion, when there are any. */
export function filmNightPicks(filmNight: FilmNight) {
  return {
    cinema: filmNight.cinema_on_watchlist.find((f) => !f.seen && f.start !== null),
    shelf:
      filmNight.shelf_on_watchlist.find((f) => !f.seen) ?? filmNight.shelf_other.find((f) => !f.seen),
  };
}

/** "Friday 19:00", local time. */
export function showtime(start: string): string {
  const at = new Date(start);
  return `${WEEKDAYS[at.getDay()]} ${pad(at.getHours())}:${pad(at.getMinutes())}`;
}

/** The best cinema match plus one shelf suggestion; null when there is nothing to say. */
export function filmNightText(filmNight: FilmNight): string | null {
  const { cinema, shelf } = filmNightPicks(filmNight);
  let first: string | null = null;
  if (cinema && cinema.start) {
    first = `${cinema.title} is at ${cinema.venue ?? "the cinema"} ${showtime(cinema.start)}`;
  }
  if (first && shelf) return `${first}, and ${shelf.title} is on your shelf`;
  if (first) return first;
  if (shelf) return `${shelf.title} is on your shelf`;
  return null;
}

/** The text to show now, or null: Thursday to Saturday only, with something to say and fresh data. */
export function visibleFilmNightText(filmNight: FilmNight | null, now: Date): string | null {
  if (filmNight === null || filmNight.stale || !isFilmNightDay(now)) return null;
  return filmNightText(filmNight);
}

/** Watchlist films that just arrived on my services; null when none, or the data is stale. */
export function streamingText(streaming: StreamingNow | null | undefined): string | null {
  if (!streaming || streaming.stale || streaming.films.length === 0) return null;
  const parts = streaming.films.slice(0, 3).map((f) => {
    const services = f.services.join(", ");
    return services ? `${f.title} (${services})` : f.title;
  });
  const more = streaming.films.length - parts.length;
  return `New on your services: ${parts.join(", ")}${more > 0 ? ` and ${more} more` : ""}`;
}

/** Thursday to Saturday only, like the rest of the card. */
export function visibleStreamingText(streaming: StreamingNow | null | undefined, now: Date): string | null {
  return isFilmNightDay(now) ? streamingText(streaming) : null;
}

export function FilmNightCard({ filmNight, streaming, contrarian, now }: Props) {
  const text = visibleFilmNightText(filmNight, now);
  const arrivals = visibleStreamingText(streaming, now);
  const pick = isFilmNightDay(now) ? contrarianLine(contrarian ?? null) : null;
  if (text === null && arrivals === null && pick === null) return null;
  return (
    <section className="film-night" aria-label="Film night">
      <div className="film-night-label">Film night</div>
      {text !== null && <div className="film-night-text">{text}</div>}
      {pick !== null && <div className="film-night-text">{pick}</div>}
      {arrivals !== null && streaming && (
        <>
          <div className="film-night-text">{arrivals}</div>
          <InfoNote text={streaming.attribution} />
        </>
      )}
    </section>
  );
}
