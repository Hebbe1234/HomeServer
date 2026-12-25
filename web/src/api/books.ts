// Types mirror the hub's GET /books (src/homeserver/api/books.py). Dates are plain YYYY-MM-DD.

export interface Book {
  title: string;
  authors: string[];
  rating: number | null;
  finished: string | null;
}

export interface Books {
  currently_reading: Book[];
  recently_finished: Book[];
  average_rating: number | null;
  as_of: string;
}

const TIMEOUT_MS = 15_000;

function isBooks(value: unknown): value is Books {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return Array.isArray(v.currently_reading) && Array.isArray(v.recently_finished) && typeof v.as_of === "string";
}

/** Load the StoryGraph books of the last year. Resolves to null on a 404 (nothing imported yet); rejects on any other failure. */
export async function fetchBooks(signal?: AbortSignal): Promise<Books | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/books?days=365", { signal: combined });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isBooks(body)) throw new Error("the hub's answer is not a book list");
  return body;
}
