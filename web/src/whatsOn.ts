import { addDays } from "./format";
import type { EventKind, WhatsOnEvent } from "./api/whatsOn";

export type Chip = "all" | "film" | "theatre" | "concert" | "library" | "culture";

export const CHIPS: { id: Chip; label: string }[] = [
  { id: "all", label: "All" },
  { id: "film", label: "Film" },
  { id: "theatre", label: "Theatre" },
  { id: "concert", label: "Concert" },
  { id: "library", label: "Library" },
  { id: "culture", label: "Culture" },
];

export const WINDOW_DAYS = 7;

export function chipOf(kind: EventKind): Exclude<Chip, "all"> {
  return kind === "film" || kind === "theatre" || kind === "concert" || kind === "library" ? kind : "culture";
}

export interface Showing {
  time: string; // HH:MM
  url: string | null;
  detail: string | null; // "3D", language
}

export interface FilmEntry {
  type: "film";
  title: string;
  seen: boolean;
  venues: { venue: string; showings: Showing[] }[];
  first: string;
}

export interface OtherEntry {
  type: "event";
  title: string;
  venue: string;
  time: string;
  url: string | null;
  free: boolean;
  first: string;
}

export type Entry = FilmEntry | OtherEntry;

export interface DaySection {
  date: string; // YYYY-MM-DD
  entries: Entry[];
}

export interface Layout {
  weekend: DaySection[]; // shown first on Thursday to Sunday; empty otherwise
  rest: DaySection[];
}

const WEEKEND = new Set([5, 6, 0]); // Friday, Saturday, Sunday
const WEEKEND_LEAD = new Set([4, 5, 6, 0]); // Thursday to Sunday

function weekday(iso: string): number {
  const [y = 0, m = 1, d = 1] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).getDay();
}

function detail(e: WhatsOnEvent): string | null {
  const parts = [e.three_d ? "3D" : null, e.language];
  const text = parts.filter((p): p is string => Boolean(p)).join(" · ");
  return text || null;
}

function entriesOf(events: WhatsOnEvent[]): Entry[] {
  const films = new Map<string, FilmEntry>();
  const entries: Entry[] = [];
  for (const e of events) {
    const time = e.start.slice(11, 16);
    if (e.kind === "film") {
      let film = films.get(e.title.toLowerCase());
      if (!film) {
        film = { type: "film", title: e.title, seen: false, venues: [], first: time };
        films.set(e.title.toLowerCase(), film);
        entries.push(film);
      }
      film.seen = film.seen || e.seen;
      if (time < film.first) film.first = time;
      let venue = film.venues.find((v) => v.venue === e.venue);
      if (!venue) {
        venue = { venue: e.venue, showings: [] };
        film.venues.push(venue);
      }
      venue.showings.push({ time, url: e.url, detail: detail(e) });
    } else {
      entries.push({ type: "event", title: e.title, venue: e.venue, time, url: e.url, free: e.free === true, first: time });
    }
  }
  for (const entry of entries) {
    if (entry.type === "film") {
      entry.venues.sort((a, b) => a.venue.localeCompare(b.venue));
      for (const v of entry.venues) v.showings.sort((a, b) => a.time.localeCompare(b.time));
    }
  }
  return entries.sort((a, b) => a.first.localeCompare(b.first) || a.title.localeCompare(b.title));
}

/** Group the events of the next seven days by day (empty days skipped), filtered by chip. */
export function buildLayout(events: WhatsOnEvent[], chip: Chip, today: string): Layout {
  const last = addDays(today, WINDOW_DAYS - 1);
  const byDay = new Map<string, WhatsOnEvent[]>();
  for (const e of events) {
    const date = e.start.slice(0, 10);
    if (date < today || date > last) continue;
    if (chip !== "all" && chipOf(e.kind) !== chip) continue;
    byDay.set(date, [...(byDay.get(date) ?? []), e]);
  }
  const days = [...byDay.keys()].sort().map((date) => ({ date, entries: entriesOf(byDay.get(date) ?? []) }));
  if (!WEEKEND_LEAD.has(weekday(today))) return { weekend: [], rest: days };
  return {
    weekend: days.filter((d) => WEEKEND.has(weekday(d.date)) && d.date <= nextSunday(today)),
    rest: days.filter((d) => !(WEEKEND.has(weekday(d.date)) && d.date <= nextSunday(today))),
  };
}

function nextSunday(today: string): string {
  return addDays(today, (7 - weekday(today)) % 7);
}

export interface ComingEntry {
  title: string;
  venue: string;
  date: string; // first date, YYYY-MM-DD
  time: string;
  url: string | null;
  free: boolean;
  more: number; // later dates of the same show
}

export interface MonthSection {
  month: string; // YYYY-MM
  entries: ComingEntry[];
}

/** Concerts and theatre after the seven-day window: each show once, on its first date, by month. */
export function buildComingUp(events: WhatsOnEvent[], chip: Chip, today: string): MonthSection[] {
  const last = addDays(today, WINDOW_DAYS - 1);
  const shows = new Map<string, ComingEntry>();
  const thisWeek = new Set<string>();
  const upcoming = events
    .filter((e) => e.kind === "concert" || e.kind === "theatre")
    .filter((e) => (chip === "all" || chip === e.kind) && e.start.slice(0, 10) >= today)
    .sort((a, b) => a.start.localeCompare(b.start));
  for (const e of upcoming) {
    const key = JSON.stringify([e.title.toLowerCase(), e.venue]);
    const date = e.start.slice(0, 10);
    if (date <= last) thisWeek.add(key);
    if (thisWeek.has(key)) continue;
    const show = shows.get(key);
    if (show) show.more += 1;
    else {
      const time = e.start.slice(11, 16);
      shows.set(key, { title: e.title, venue: e.venue, date, time, url: e.url, free: e.free, more: 0 });
    }
  }
  const months = new Map<string, ComingEntry[]>();
  for (const show of shows.values()) {
    const month = show.date.slice(0, 7);
    months.set(month, [...(months.get(month) ?? []), show]);
  }
  return [...months].map(([month, entries]) => ({ month, entries }));
}
