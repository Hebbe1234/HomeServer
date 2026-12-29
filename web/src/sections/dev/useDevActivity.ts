import { fetchDevActivity, type DevActivity } from "../../api/devActivity";
import { usePolled } from "../../hooks/usePolled";

/** Every dev section, and the claude-usage and agent-yield sections, refresh this often while the page is open. */
export const DEV_POLL_MS = 15 * 60_000;

let inFlight: Promise<DevActivity> | null = null;

/** One request for every caller that asks while it is in flight; the next ask after it settles fetches again. */
function requestDevActivity(): Promise<DevActivity> {
  if (inFlight) return inFlight;
  const request = fetchDevActivity();
  inFlight = request;
  const clear = () => {
    if (inFlight === request) inFlight = null;
  };
  request.then(clear, clear);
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
