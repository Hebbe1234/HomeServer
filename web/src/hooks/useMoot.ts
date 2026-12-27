import { fetchMoot, type Moot } from "../api/moot";
import { usePolledWithRefetch } from "./usePolled";

export const MOOT_POLL_MS = 5 * 60_000;

/** The open moot suggestion (null when none or not loaded yet), plus a refetch. */
export function useMoot(intervalMs: number = MOOT_POLL_MS): { moot: Moot | null; refetch: () => void } {
  const { value, refetch } = usePolledWithRefetch(fetchMoot, intervalMs);
  return { moot: value, refetch };
}
