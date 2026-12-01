import { fetchTriage, type Triage } from "../api/triage";
import { usePolled } from "./usePolled";

export const TRIAGE_POLL_MS = 5 * 60_000;

/** The latest triage list, or null until one arrives. */
export function useTriage(intervalMs: number = TRIAGE_POLL_MS): Triage | null {
  return usePolled(fetchTriage, intervalMs);
}
