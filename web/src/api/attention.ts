// Mirrors the hub's GET /attention (src/homeserver/api/attention.py): most urgent first.

export type AttentionTopic = "home" | "outdoors" | "me" | "upkeep";

export interface AttentionItem {
  id: string; // birthday | almanac | reentry | arr-disk | welfare
  text: string;
  topic: AttentionTopic;
}

const TIMEOUT_MS = 15_000;
const TOPICS: readonly string[] = ["home", "outdoors", "me", "upkeep"];

function isAttentionItem(value: unknown): value is AttentionItem {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "string" &&
    typeof v.text === "string" &&
    v.text !== "" &&
    typeof v.topic === "string" &&
    TOPICS.includes(v.topic)
  );
}

/** Load what needs attention. Rejects on any failure; the line then simply stays hidden. */
export async function fetchAttention(signal?: AbortSignal): Promise<AttentionItem[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/attention", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  const items = (body as { items?: unknown } | null)?.items;
  if (!Array.isArray(items)) throw new Error("the hub's answer has no attention items");
  return items.filter(isAttentionItem);
}
