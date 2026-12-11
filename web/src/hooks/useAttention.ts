import { fetchAttention, type AttentionItem } from "../api/attention";
import { usePolled } from "./usePolled";

export const ATTENTION_POLL_MS = 5 * 60_000;

/** What needs attention now, or null until an answer arrives (or when the hub does not answer). */
export function useAttention(intervalMs: number = ATTENTION_POLL_MS): AttentionItem[] | null {
  return usePolled(fetchAttention, intervalMs);
}
