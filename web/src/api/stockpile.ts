// Mirrors the hub's GET /stockpile, POST /stockpile/add and POST /stockpile/undo (src/homeserver/api/stockpile.py).

export interface StockpileFilm {
  tmdb_id: number;
  title: string;
  size_gb: number;
}

export interface StockpileOffer {
  text: string;
  total_gb: number;
  films: StockpileFilm[];
}

export interface Stockpile {
  /** The standing offer; null when there is nothing to offer. */
  offer: StockpileOffer | null;
  /** Films of the latest add that an undo would still remove. */
  added: { id: number; title: string }[];
}

const TIMEOUT_MS = 30_000;

/** Load the offer. Rejects on any failure. */
export async function fetchStockpile(signal?: AbortSignal): Promise<Stockpile> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/stockpile", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  const offer = body.offer as Partial<StockpileOffer> | null | undefined;
  const added = Array.isArray(body.added) ? (body.added as { id: number; title: string }[]) : [];
  if (offer && typeof offer.text === "string" && Array.isArray(offer.films)) {
    return { offer: offer as StockpileOffer, added };
  }
  return { offer: null, added };
}

/** Add the offered films to Radarr (the only way anything is added). */
export async function addStockpile(): Promise<void> {
  const response = await fetch("/stockpile/add", { method: "POST" });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}

/** Remove the latest add's films that are not downloaded yet. */
export async function undoStockpile(): Promise<void> {
  const response = await fetch("/stockpile/undo", { method: "POST" });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
