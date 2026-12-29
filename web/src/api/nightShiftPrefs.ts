// Which "While you were away" groups this browser wants to see. Stored as the list of hidden
// keys, so anything new is shown by default.
import type { NightShift } from "./nightShift";

const KEY = "night-shift-hidden";

type Store = Pick<Storage, "getItem" | "setItem">;

export const SHIPPED = "shipped";
export const HICCUPS = "hiccups";
export const newKey = (page: string): string => `new:${page}`;

function defaultStore(): Store | null {
  try {
    return localStorage;
  } catch {
    return null;
  }
}

export function readHidden(storage: Store | null = defaultStore()): Set<string> {
  try {
    const raw = storage?.getItem(KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === "string") : []);
  } catch {
    return new Set();
  }
}

const listeners = new Set<() => void>();

/** Told after every change of the choice, here or in another tab. */
export function subscribeHidden(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

export function setHidden(key: string, hidden: boolean, storage: Store | null = defaultStore()): void {
  const next = readHidden(storage);
  if (hidden) next.add(key);
  else next.delete(key);
  try {
    storage?.setItem(KEY, JSON.stringify([...next]));
  } catch {
    // Private mode or full storage: the choice just does not stick.
  }
  listeners.forEach((tell) => tell());
}

/** The briefing without the groups the user switched off. */
export function applyPrefs(data: NightShift, hidden: Set<string>): NightShift {
  return {
    ...data,
    shipped: hidden.has(SHIPPED) ? [] : data.shipped,
    newRecords: data.newRecords.filter((n) => !hidden.has(newKey(n.page))),
    hiccups: hidden.has(HICCUPS) ? [] : data.hiccups,
    fieldWarnings: hidden.has(HICCUPS) ? [] : data.fieldWarnings,
  };
}
