import { fetchAttention, type AttentionItem } from "../api/attention";
import { usePolledWithRefetch } from "./usePolled";

export const ATTENTION_POLL_MS = 5 * 60_000;

/**
 * What needs attention now (null until an answer arrives, or when the hub does not answer), and a
 * `refetch` for when something changes it, such as guest mode.
 */
export function useAttention(intervalMs: number = ATTENTION_POLL_MS): {
  items: AttentionItem[] | null;
  refetch: () => void;
} {
  const { value, refetch } = usePolledWithRefetch(fetchAttention, intervalMs);
  return { items: value, refetch };
}
