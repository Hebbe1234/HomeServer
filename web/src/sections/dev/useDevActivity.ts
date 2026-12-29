import { fetchDevActivity, type DevActivity } from "../../api/devActivity";
import { usePolled } from "../../hooks/usePolled";
import { shared } from "../shared";

/** Every dev section, and the claude-usage and agent-yield sections, refresh this often while the page is open. */
export const DEV_POLL_MS = 15 * 60_000;

const request = shared<DevActivity>(() => fetchDevActivity());

export const useDevOutcome = request.useOutcome;

/** The dev counts and history, or null until the hub first answers. Refreshes; a failed refresh keeps the old data. */
export function useDevActivity(): DevActivity | null {
  return usePolled(request.load, DEV_POLL_MS);
}
