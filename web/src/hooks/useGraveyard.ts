import { fetchGraveyard, type Graveyard } from "../api/graveyard";
import { usePolled } from "./usePolled";

export const GRAVEYARD_POLL_MS = 15 * 60_000;

/** The latest good graveyard, or null until one arrives (also when the hub has no task data). */
export function useGraveyard(
  intervalMs: number = GRAVEYARD_POLL_MS,
): Graveyard | null {
  return usePolled(fetchGraveyard, intervalMs);
}
