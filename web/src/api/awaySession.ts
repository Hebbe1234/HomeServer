// "Away" means this browser had not been used for a good while, not "has not pressed Dismiss".
// The page stamps a heartbeat while it is open; a load after a long silence is an away session.

const ACTIVE_KEY = "night-shift-last-active";
export const AWAY_AFTER_MS = 6 * 60 * 60 * 1000;
const HEARTBEAT_MS = 60_000;

type Store = Pick<Storage, "getItem" | "setItem">;

export interface AwaySession {
  away: boolean;
  /** When the screen was last used (ISO), if it was an away session. */
  since: string | null;
}

let session: AwaySession | null = null;

function defaultStore(): Store | null {
  try {
    return localStorage;
  } catch {
    return null;
  }
}

export function touch(now: number = Date.now(), storage: Store | null = defaultStore()): void {
  try {
    storage?.setItem(ACTIVE_KEY, new Date(now).toISOString());
  } catch {
    // Private mode or full storage: the line just never appears.
  }
}

/** Decide once per page load whether this is an away session, then keep the heartbeat going. */
export function beginSession(now: number = Date.now(), storage: Store | null = defaultStore()): AwaySession {
  if (session) return session;
  let last: string | null;
  try {
    last = storage?.getItem(ACTIVE_KEY) ?? null;
  } catch {
    last = null;
  }
  const lastMs = last ? Date.parse(last) : NaN;
  const away = Number.isFinite(lastMs) && now - lastMs >= AWAY_AFTER_MS;
  session = { away, since: away ? last : null };
  touch(now, storage);
  return session;
}

/** Start the heartbeat (browser only; tests call `touch` themselves). */
export function startHeartbeat(): () => void {
  const timer = setInterval(() => touch(), HEARTBEAT_MS);
  const onHide = () => touch();
  window.addEventListener("pagehide", onHide);
  return () => {
    clearInterval(timer);
    window.removeEventListener("pagehide", onHide);
  };
}

export function resetSession(): void {
  session = null;
}
