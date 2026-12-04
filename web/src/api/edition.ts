// Types mirror the hub's GET /edition (src/homeserver/api/edition.py, edition_job.py).

export interface EditionItem {
  title: string;
  link: string;
  outlet: string;
  published_at: string;
}

export interface EditionStory {
  headline: string;
  outlets: string[];
  local: boolean;
  items: EditionItem[];
}

export interface Edition {
  date: string;
  title: string;
  weekend: boolean;
  closing: string;
  stories: EditionStory[];
}

const TIMEOUT_MS = 15_000;

function isEdition(v: Record<string, unknown>): boolean {
  return (
    v.available === true &&
    typeof v.title === "string" &&
    typeof v.closing === "string" &&
    Array.isArray(v.stories)
  );
}

/**
 * Today's frozen edition, or null when it is disabled (404), not built yet or unavailable.
 * Rejects on any other failure.
 */
export async function fetchEdition(signal?: AbortSignal): Promise<Edition | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/edition", { signal: combined });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (typeof body !== "object" || body === null) throw new Error("the hub's answer is not an edition");
  const v = body as Record<string, unknown>;
  if (v.available === false) return null;
  if (!isEdition(v)) throw new Error("the hub's answer is not an edition");
  return body as Edition;
}

/** Instapaper's add-a-link page (#368); opens with the link and title filled in. */
export function saveToReadLaterHref(item: { link: string; title: string }): string {
  const q = new URLSearchParams({ url: item.link, title: item.title });
  return `https://www.instapaper.com/edit?${q.toString()}`;
}
