// Types mirror the hub's GET /search (src/homeserver/api/search.py).

export interface SearchResult {
  ref: string;
  title: string;
  snippet: string; // HTML-safe; matched words are wrapped in <mark>
  day: string | null;
  page: string | null; // source page key (pages/registry.ts)
}

export interface SearchGroup {
  source: string;
  total: number;
  results: SearchResult[];
}

export interface SearchAnswer {
  query: string;
  total: number;
  groups: SearchGroup[];
}

const TIMEOUT_MS = 10_000;

function isAnswer(value: unknown): value is SearchAnswer {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.query === "string" && typeof v.total === "number" && Array.isArray(v.groups);
}

/** Search everything the hub stores. Rejects on any failure. */
export async function fetchSearch(q: string, signal?: AbortSignal): Promise<SearchAnswer> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch(`/search?q=${encodeURIComponent(q)}`, { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isAnswer(body)) throw new Error("the hub's answer is not a search result");
  return body;
}

export type SnippetPart = { text: string; mark: boolean };

const ENTITIES: Record<string, string> = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&#x27;": "'" };

function decode(text: string): string {
  return text.replace(/&(?:amp|lt|gt|quot|#39|#x27);/g, (m) => ENTITIES[m] ?? m);
}

/** Split an HTML-safe snippet into plain text and highlighted parts, without injecting HTML. */
export function parseSnippet(snippet: string): SnippetPart[] {
  const parts: SnippetPart[] = [];
  const re = /<mark>(.*?)<\/mark>/gs;
  let last = 0;
  for (const m of snippet.matchAll(re)) {
    if (m.index > last) parts.push({ text: decode(snippet.slice(last, m.index)), mark: false });
    parts.push({ text: decode(m[1] ?? ""), mark: true });
    last = m.index + m[0].length;
  }
  if (last < snippet.length) parts.push({ text: decode(snippet.slice(last)), mark: false });
  return parts;
}
