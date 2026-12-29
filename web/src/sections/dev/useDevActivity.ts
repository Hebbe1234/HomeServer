import { useEffect, useState } from "react";

import { fetchDevActivity, type DevActivity } from "../../api/devActivity";
import { usePolled } from "../../hooks/usePolled";

/** Every dev section, and the claude-usage and agent-yield sections, refresh this often while the page is open. */
export const DEV_POLL_MS = 15 * 60_000;

let inFlight: Promise<DevActivity> | null = null;
/** Told how each request ended. */
const listeners = new Set<(ok: boolean) => void>();

/** One request for every caller that asks while it is in flight; the next ask after it settles fetches again. */
function requestDevActivity(): Promise<DevActivity> {
  if (inFlight) return inFlight;
  const request = fetchDevActivity();
  inFlight = request;
  const clear = () => {
    if (inFlight === request) inFlight = null;
  };
  request.then(clear, clear);
  request.then(
    () => listeners.forEach((tell) => tell(true)),
    () => listeners.forEach((tell) => tell(false)),
  );
  return request;
}

// Module-level so that usePolled's load stays the same function between renders.
function loadDevActivity(): Promise<DevActivity> {
  return requestDevActivity();
}

/** The dev counts and history, or null until the hub first answers. Refreshes; a failed refresh keeps the old data. */
export function useDevActivity(): DevActivity | null {
  return usePolled(loadDevActivity, DEV_POLL_MS);
}

/**
 * True when the sections' requests have only failed since the caller was mounted. It asks nothing
 * itself: with the dev sections moved away there is nothing to report.
 */
export function useDevUnreachable(): boolean {
  const [state, setState] = useState({ loaded: false, failed: false });
  useEffect(() => {
    const tell = (ok: boolean) =>
      setState((old) => ({ loaded: old.loaded || ok, failed: old.failed || !ok }));
    listeners.add(tell);
    return () => {
      listeners.delete(tell);
    };
  }, []);
  return state.failed && !state.loaded;
}
