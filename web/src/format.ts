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
