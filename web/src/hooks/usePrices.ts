import { fetchPrices, type Prices } from "../api/prices";
import { usePolled } from "./usePolled";

export const PRICES_POLL_MS = 15 * 60_000; // the hub itself only refreshes the prices slowly

/** The latest good price list, or null until one arrives. A failed refetch keeps the old one. */
export function usePrices(intervalMs: number = PRICES_POLL_MS): Prices | null {
  return usePolled(fetchPrices, intervalMs);
}
