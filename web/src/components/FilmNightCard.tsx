import type { FilmNight } from "../api/filmNight";

interface Props {
  filmNight: FilmNight | null;
  now: Date;
}

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** Thursday to Saturday, local time: when a film night is being planned. */
export function isFilmNightDay(now: Date): boolean {
  const day = now.getDay();
  return day >= 4 && day <= 6;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** The best cinema match plus one shelf suggestion; null when there is nothing to say. */
export function filmNightText(filmNight: FilmNight): string | null {
  const cinema = filmNight.cinema_on_watchlist.find((f) => !f.seen && f.start !== null);
  const shelf =
    filmNight.shelf_on_watchlist.find((f) => !f.seen) ?? filmNight.shelf_other.find((f) => !f.seen);
  let first: string | null = null;
  if (cinema && cinema.start) {
    const start = new Date(cinema.start);
    first = `${cinema.title} is at ${cinema.venue ?? "the cinema"} ${WEEKDAYS[start.getDay()]} ${pad(start.getHours())}:${pad(start.getMinutes())}`;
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

export function FilmNightCard({ filmNight, now }: Props) {
  const text = visibleFilmNightText(filmNight, now);
  if (text === null) return null;
  return (
    <section className="film-night" aria-label="Film night">
      <div className="film-night-label">Film night</div>
      <div className="film-night-text">{text}</div>
    </section>
  );
}
