// Types mirror the hub's GET /notes (src/homeserver/api/notes.py).

export interface NoteItem {
  path: string;
  title: string;
  tags: string[];
  mtime: string;
}

export interface TagCount {
  tag: string;
  count: number;
}

export interface NoteLink {
  target: string;
  /** The indexed note the link points to, or null when none matches. */
  path: string | null;
}

export interface Note extends NoteItem {
  text: string;
  links: NoteLink[];
  backlinks: { path: string; title: string }[];
}

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return (await response.json()) as T;
}

export function fetchNotes(tag: string | null, signal?: AbortSignal): Promise<NoteItem[]> {
  const query = tag ? `?tag=${encodeURIComponent(tag)}` : "";
  return getJson<NoteItem[]>(`/notes${query}`, signal);
}

export function fetchNoteTags(signal?: AbortSignal): Promise<TagCount[]> {
  return getJson<TagCount[]>("/notes/tags", signal);
}

export function fetchNote(path: string, signal?: AbortSignal): Promise<Note> {
  return getJson<Note>(`/notes/${path.split("/").map(encodeURIComponent).join("/")}`, signal);
}
