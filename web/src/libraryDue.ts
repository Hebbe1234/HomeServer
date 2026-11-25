const DAY_MS = 86_400_000;

function dayNumber(iso: string): number {
  const [y = 0, m = 1, d = 1] = iso.slice(0, 10).split("-").map(Number);
  return Date.UTC(y, m - 1, d) / DAY_MS;
}

/** Loans due within this many days (inclusive) are highlighted. */
export const DUE_SOON_DAYS = 7;

/** True when `due` is today, within the next 7 days, or already past. */
export function isDueSoon(due: string, today: string): boolean {
  return dayNumber(due) - dayNumber(today) <= DUE_SOON_DAYS;
}
