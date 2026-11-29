// Types mirror the hub's GET /reading-list (src/homeserver/api/reading_list.py).

export interface ReadingItem {
  id: string;
  title: string;
  url: string | null;
  domain: string | null;
  saved_at: string;
  progress: number; // 0..1
  liked: boolean;
  archived: boolean;
  /** The hub holds a local copy of the page (GET /instapaper/{id}/offline). */
  offline: boolean;
  tags: string[];
  folder: string;
}

export interface ReadingFolder {
  slug: string;
  title: string;
  count: number;
  unread: number;
}

export interface OfflineCopies {
  saved: number;
  total: number;
  /** Gone from Instapaper but the local copy is kept. */
  rescued: number;
}

export interface ReadingList {
  folders: ReadingFolder[];
  items: ReadingItem[];
  unread_total: number;
  oldest_unread: string | null;
  as_of: string | null;
  stale: boolean;
  copies: OfflineCopies;
  rescued: ReadingItem[];
}

const TIMEOUT_MS = 15_000;

function isReadingList(value: unknown): value is ReadingList {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return Array.isArray(v.folders) && Array.isArray(v.items) && typeof v.unread_total === "number";
}

/** Load the reading list. Rejects on any failure. */
export async function fetchReadingList(signal?: AbortSignal): Promise<ReadingList> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/reading-list", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isReadingList(body)) throw new Error("the hub's answer is not a reading list");
  return body;
}
