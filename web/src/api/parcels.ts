// Types mirror the hub's /parcels REST (src/homeserver/api/parcels.py).

export interface Parcel {
  id: number;
  tracking_number: string;
  carrier: string | null;
  label: string;
  status: string; // registered, in_transit, out_for_delivery, delivered, exception, unknown
  status_text: string | null;
  eta: string | null;
  last_event_at: string | null;
  delivered_at: string | null;
  archived: boolean;
  created_at: string;
}

const TIMEOUT_MS = 15_000;

function isParcel(value: unknown): value is Parcel {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.id === "number" && typeof v.tracking_number === "string" && typeof v.status === "string";
}

/** Load every parcel, active ones first. Rejects on any failure. */
export async function fetchParcels(signal?: AbortSignal): Promise<Parcel[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/parcels", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!Array.isArray(body) || !body.every(isParcel)) throw new Error("the hub's answer is not a parcel list");
  return body;
}

/** Follow a parcel. Throws an Error with the hub's reason (for example a duplicate number). */
export async function addParcel(number: string, label: string): Promise<Parcel> {
  const response = await fetch("/parcels", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ number, label }),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (response.status === 409) throw new Error("This tracking number is already followed");
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return (await response.json()) as Parcel;
}

export async function deleteParcel(id: number): Promise<void> {
  const response = await fetch(`/parcels/${id}`, { method: "DELETE", signal: AbortSignal.timeout(TIMEOUT_MS) });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}

/** Not delivered and not archived. */
export function isActive(p: Parcel): boolean {
  return !p.archived && p.status !== "delivered";
}
