import { useSyncExternalStore } from "react";

import { ADMIN_TOKEN_KEY, clearAdminToken, getAdminToken, onAdminTokenChange, setAdminToken } from "../api/admin";

const REJECTED = "The hub rejected that token. Enter it again.";
/** Neutral: the other tab may have had it refused, or the owner chose to forget it. */
const REMOVED_ELSEWHERE = "The admin token was removed on another tab.";

// One store for the whole app: every user of the token learns of a change at once.
let notice: string | null = null;
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((listener) => listener());

/** A token, however it arrived, ends the complaint about the last one. */
function changed(): void {
  if (getAdminToken() !== null) notice = null;
  notify();
}

onAdminTokenChange(changed);
window.addEventListener("storage", (event) => {
  if (event.key !== null && event.key !== ADMIN_TOKEN_KEY) return;
  // Another tab. Say why this one locks, if it had a token to lose.
  if (event.key !== null && event.oldValue && getAdminToken() === null) notice = REMOVED_ELSEWHERE;
  changed();
});

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * The hub refused the token; `used` is the one the request was sent with. Does nothing when the token
 * is already gone, so many refusals count once, or when a newer one has been saved since.
 */
function reject(used?: string): void {
  const current = getAdminToken();
  if (current === null || (used !== undefined && used !== current)) return;
  notice = REJECTED;
  clearAdminToken();
}

/** Drop the token. When it is already gone, the reason why it went stays. */
function forget(): void {
  if (getAdminToken() === null) return notify();
  notice = null;
  clearAdminToken();
}

export interface AdminTokenState {
  token: string | null;
  /** Why there is no token any more, or null. */
  notice: string | null;
  save: (token: string) => void;
  reject: (used?: string) => void;
  forget: () => void;
}

export function useAdminToken(): AdminTokenState {
  const token = useSyncExternalStore(subscribe, getAdminToken);
  const why = useSyncExternalStore(subscribe, () => notice);
  return { token, notice: why, save: setAdminToken, reject, forget };
}

/** For tests. */
export function resetAdminToken(): void {
  notice = null;
  notify();
}
