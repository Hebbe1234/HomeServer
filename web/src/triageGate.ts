/** When the Day screen opens the evening triage by itself: once per local day, from a set time. */

export const TRIAGE_OPENED_KEY = "triage-auto-opened";

const pad = (n: number): string => String(n).padStart(2, "0");

/** The local calendar day of `now` as YYYY-MM-DD. */
export const localDay = (now: Date): string =>
  `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;

/** Minutes after local midnight for "HH:MM"; null when it is not a valid time. */
export function minutesOf(hhmm: string): number | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm.trim());
  if (!m) return null;
  const h = Number(m[1]);
  const min = Number(m[2]);
  return h <= 23 && min <= 59 ? h * 60 + min : null;
}

/**
 * True when the triage should open now: at or after `triggerTime` (a bad value counts as
 * `fallback`), tasks remain, and it has not been opened on this local day yet.
 */
export function shouldAutoOpenTriage(
  now: Date,
  triggerTime: string,
  remaining: number,
  openedDay: string | null,
  fallback = "16:30",
): boolean {
  if (remaining <= 0) return false;
  if (openedDay === localDay(now)) return false;
  const at = minutesOf(triggerTime) ?? minutesOf(fallback);
  if (at === null) return false;
  return now.getHours() * 60 + now.getMinutes() >= at;
}

export function readOpenedDay(): string | null {
  try {
    return window.localStorage.getItem(TRIAGE_OPENED_KEY);
  } catch {
    return null;
  }
}

export function rememberOpened(now: Date): void {
  try {
    window.localStorage.setItem(TRIAGE_OPENED_KEY, localDay(now));
  } catch {
    // Private mode: it may open again on the next visit, which is harmless.
  }
}
