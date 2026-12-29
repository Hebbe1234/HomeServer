import { useSyncExternalStore } from "react";

import { ADMIN_TOKEN_KEY, clearAdminToken, getAdminToken, onAdminTokenChange, setAdminToken } from "../api/admin";

const REJECTED = "The hub rejected that token. Enter it again.";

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
  if (event.key === null || event.key === ADMIN_TOKEN_KEY) changed(); // another tab
});

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The hub refused the token. Does nothing when it is already gone, so many refusals count once. */
function reject(): void {
  if (getAdminToken() === null) return;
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
  reject: () => void;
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
