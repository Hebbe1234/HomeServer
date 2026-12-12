// Health warnings the user dismissed in this browser; each comes back the next day.

import { isoDate } from "./format";

const PREFIX = "health-dismissed:";

type Store = Pick<Storage, "getItem" | "setItem">;

function defaultStore(): Store | null {
  try {
    return localStorage;
  } catch {
    return null;
  }
}

export function isDismissed(key: string, now: Date = new Date(), storage: Store | null = defaultStore()): boolean {
  try {
    return storage?.getItem(PREFIX + key) === isoDate(now);
  } catch {
    return false;
  }
}

export function dismiss(key: string, now: Date = new Date(), storage: Store | null = defaultStore()): void {
  try {
    storage?.setItem(PREFIX + key, isoDate(now));
  } catch {
    // Private mode or full storage: the warning just stays until reload.
  }
}
