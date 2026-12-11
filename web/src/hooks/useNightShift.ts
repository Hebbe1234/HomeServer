import { useCallback, useEffect, useState } from "react";

import { beginSession, startHeartbeat } from "../api/awaySession";
import { fetchNightShift, readLastSeen, type NightShift } from "../api/nightShift";
import { usePolled } from "./usePolled";

export const NIGHT_SHIFT_POLL_MS = 30 * 60_000;

/**
 * What changed while the owner was away: since this browser was last used, and only when that was
 * long ago (null otherwise). `always` is for the details page, which shows what there is since the
 * last time it was looked at even without a long gap. `since` is read once, so a later
 * `writeLastSeen` does not empty what is on screen.
 */
export function useNightShift(
  options: { always?: boolean; intervalMs?: number } = {},
): NightShift | null {
  const { always = false, intervalMs = NIGHT_SHIFT_POLL_MS } = options;
  const [session] = useState(() => beginSession());
  const [since] = useState(() => session.since ?? readLastSeen());
  useEffect(() => startHeartbeat(), []);
  const load = useCallback((signal: AbortSignal) => fetchNightShift(since, signal), [since]);
  const data = usePolled(load, intervalMs);
  return session.away || always ? data : null;
}
