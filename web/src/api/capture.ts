// Mirrors the hub's GET /capture and POST /capture/{id}/(task|archive|dismiss) (src/homeserver/api/capture.py).

export interface CaptureItem {
  id: number;
  kind: "link" | "text";
  text: string | null;
  url: string | null;
  app: string | null;
  createdAt: string;
}

export type CaptureAction = "task" | "archive" | "dismiss";

const TIMEOUT_MS = 15_000;

function parseItem(value: unknown): CaptureItem | null {
  if (typeof value !== "object" || value === null) return null;
  const v = value as Record<string, unknown>;
  if (typeof v.id !== "number" || typeof v.created_at !== "string") return null;
  return {
    id: v.id,
    kind: v.kind === "link" ? "link" : "text",
    text: typeof v.text === "string" ? v.text : null,
    url: typeof v.url === "string" ? v.url : null,
    app: typeof v.app === "string" ? v.app : null,
    createdAt: v.created_at,
  };
}

/** Load the items still to triage, newest first. Rejects on any failure. */
export async function fetchInbox(signal?: AbortSignal): Promise<CaptureItem[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/capture?status=new&limit=200", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (!Array.isArray(body.items)) throw new Error("not a capture list");
  return body.items.map(parseItem).filter((i): i is CaptureItem => i !== null);
}

/**
 * Apply an action to one item. A 409 means it was already handled elsewhere, which is the outcome
 * wanted; any other failure rejects and the item stays as it was.
 */
export async function actOnCapture(id: number, action: CaptureAction): Promise<void> {
  const response = await fetch(`/capture/${id}/${action}`, {
    method: "POST",
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (response.status === 409) return;
  if (!response.ok) {
    throw new Error(
      action === "task" && response.status === 502
        ? "Todoist did not accept the task"
        : `the hub answered HTTP ${response.status}`,
    );
  }
}
