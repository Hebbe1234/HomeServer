// When this browser last opened each source page (ISO), kept per source in localStorage.

const PREFIX = "source-seen:";

type Store = Pick<Storage, "getItem" | "setItem">;

function defaultStore(): Store | null {
  try {
    return localStorage;
  } catch {
    return null;
  }
}

export function readSeenAt(id: string, storage: Store | null = defaultStore()): string | null {
  try {
    return storage?.getItem(PREFIX + id) ?? null;
  } catch {
    return null;
  }
}

export function markSeen(id: string, now: Date = new Date(), storage: Store | null = defaultStore()): void {
  try {
    storage?.setItem(PREFIX + id, now.toISOString());
  } catch {
    // Private mode or full storage: the dot just stays.
  }
}
