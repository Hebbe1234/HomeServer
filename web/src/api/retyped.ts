// Mirrors the hub's /admin/retyped routes (src/homeserver/api/retyped.py).

export interface RetypedPattern {
  id: number;
  count: number;
  first_seen: string;
  last_seen: string;
  quotes: string[];
  status: "new" | "accepted";
  draft_text: string | null;
}

const TIMEOUT_MS = 15_000;

/** The open patterns. Rejects on any failure, including 404 while the feature is off. */
export async function fetchRetyped(signal?: AbortSignal): Promise<RetypedPattern[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/admin/retyped", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as RetypedPattern[];
  if (!Array.isArray(body)) throw new Error("unexpected retyped list");
  return body;
}

/** When the hub last scanned, or null before the first scan. */
export async function fetchRetypedScan(signal?: AbortSignal): Promise<string | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/admin/retyped/scan", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as { scanned_at: string | null };
  return body.scanned_at;
}

async function post(id: number, action: "accept" | "edit" | "dismiss", body?: unknown): Promise<Response> {
  const response = await fetch(`/admin/retyped/${id}/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return response;
}

/** Marks the pattern accepted and returns the draft line to paste. */
export async function acceptRetyped(id: number): Promise<string> {
  const body = (await (await post(id, "accept")).json()) as { draft_text: string };
  return body.draft_text;
}

export async function editRetyped(id: number, draftText: string): Promise<void> {
  await post(id, "edit", { draft_text: draftText });
}

export async function dismissRetyped(id: number): Promise<void> {
  await post(id, "dismiss");
}
