// All user-visible date wording lives here, so a later language switch (issue #164) has one place
// to change.
const LOCALE = "en-GB";

export interface DateParts {
  weekday: string;
  weekdayShort: string;
  day: string;
  month: string;
}

const EMPTY: DateParts = { weekday: "", weekdayShort: "", day: "", month: "" };

/** YYYY-MM-DD of a moment in the viewer's own time zone. */
export function isoDate(moment: Date): string {
  const month = String(moment.getMonth() + 1).padStart(2, "0");
  const day = String(moment.getDate()).padStart(2, "0");
  return `${moment.getFullYear()}-${month}-${day}`;
}

/** Wording for a plain calendar date. It is never shifted by the viewer's time zone. */
export function formatDate(iso: string): DateParts {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!match) return EMPTY;
  const [year, month, day] = [Number(match[1]), Number(match[2]), Number(match[3])];
  const date = new Date(year, month - 1, day);
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) {
    return EMPTY;
  }
  const part = (options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat(LOCALE, options).format(date);
  return {
    weekday: part({ weekday: "long" }),
    weekdayShort: part({ weekday: "short" }),
    day: String(day),
    month: part({ month: "long" }),
  };
}

/** "20 Nov" for the date part of an ISO date or datetime; empty if it is not one. */
export function formatDayMonth(iso: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!match) return "";
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return `${date.getDate()} ${new Intl.DateTimeFormat(LOCALE, { month: "short" }).format(date)}`;
}

/** "HH:MM" as written in an ISO datetime (the hub already uses the home time zone); "" if none. */
export function clockTime(iso: string | null): string {
  const match = iso ? /T(\d{2}:\d{2})/.exec(iso) : null;
  return match?.[1] ?? "";
}

/** "HH:MM" of a moment in the viewer's own time zone. */
export function formatClock(moment: Date): string {
  return `${String(moment.getHours()).padStart(2, "0")}:${String(moment.getMinutes()).padStart(2, "0")}`;
}

/** The plain date `days` after `iso` (YYYY-MM-DD), never shifted by a time zone. */
export function addDays(iso: string, days: number): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!match) return iso;
  const moved = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]) + days));
  return moved.toISOString().slice(0, 10);
}

/** A rating out of five as stars, halves included. */
export function stars(rating: number): string {
  const whole = Math.floor(rating);
  return "★".repeat(whole) + (rating - whole >= 0.5 ? "½" : "");
}

/** The hub holds data from today to this many days ahead. */
export const MAX_DAY_OFFSET = 13;
