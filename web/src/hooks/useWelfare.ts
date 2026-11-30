import { fetchWelfare, type WelfareStatus } from "../api/welfare";
import { usePolled } from "./usePolled";

export const WELFARE_POLL_MS = 5 * 60_000;

/** The welfare state, or null until the hub has answered (or when it fails). */
export function useWelfare(
  intervalMs: number = WELFARE_POLL_MS,
): WelfareStatus | null {
  return usePolled(fetchWelfare, intervalMs);
}
