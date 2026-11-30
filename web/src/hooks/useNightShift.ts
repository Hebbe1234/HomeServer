import { useCallback, useState } from "react";

import { fetchNightShift, readLastSeen, type NightShift } from "../api/nightShift";
import { usePolled } from "./usePolled";

export const NIGHT_SHIFT_POLL_MS = 30 * 60_000;

/**
 * What changed since this browser last opened or dismissed the card. `since` is read once, so a
 * later `writeLastSeen` does not empty the card the owner is reading.
 */
export function useNightShift(intervalMs: number = NIGHT_SHIFT_POLL_MS): NightShift | null {
  const [since] = useState(() => readLastSeen());
  const load = useCallback((signal: AbortSignal) => fetchNightShift(since, signal), [since]);
  return usePolled(load, intervalMs);
}
