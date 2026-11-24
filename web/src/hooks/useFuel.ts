import { fetchFuel, type Fuel } from "../api/fuel";
import { usePolled } from "./usePolled";

export const FUEL_POLL_MS = 30 * 60_000; // the hub fetches the price a few times a day

/** The latest good petrol price history, or null until one arrives. */
export function useFuel(intervalMs: number = FUEL_POLL_MS): Fuel | null {
  return usePolled(fetchFuel, intervalMs);
}
