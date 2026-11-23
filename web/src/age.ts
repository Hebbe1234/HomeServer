const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** How long ago `asOf` was, as short wording ("5 min", "2 h", "3 days"), for "<name>: 2 h old". */
export function formatAge(asOf: string, now: Date): string {
  const then = new Date(asOf).getTime();
  if (Number.isNaN(then)) return "a while";
  const age = Math.max(0, now.getTime() - then);
  if (age < MINUTE) return "under a minute";
  if (age < HOUR) return `${Math.floor(age / MINUTE)} min`;
  if (age < DAY) return `${Math.floor(age / HOUR)} h`;
  const days = Math.floor(age / DAY);
  return days === 1 ? "1 day" : `${days} days`;
}
