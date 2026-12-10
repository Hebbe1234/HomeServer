import { fetchWorthIt, type WorthItCardData } from "../api/worthIt";
import { usePolled } from "./usePolled";

export const WORTH_IT_POLL_MS = 30 * 60_000;

/** The purchase to ask about, or null until one arrives (also when none is due). */
export function useWorthIt(intervalMs: number = WORTH_IT_POLL_MS): WorthItCardData | null {
  return usePolled(fetchWorthIt, intervalMs);
}
