import { fetchContrarian, type ContrarianPick } from "../api/contrarian";
import { usePolled } from "./usePolled";

export const CONTRARIAN_POLL_MS = 60 * 60_000; // one pick a month

/** This month's contrarian pick, or null until known (also when there is none). */
export function useContrarian(intervalMs: number = CONTRARIAN_POLL_MS): ContrarianPick | null {
  return usePolled(fetchContrarian, intervalMs);
}
