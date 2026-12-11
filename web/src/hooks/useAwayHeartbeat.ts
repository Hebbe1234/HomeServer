import { useEffect } from "react";

import { beginSession, startHeartbeat } from "../api/awaySession";

/**
 * Keeps the "this browser is in use" heartbeat going while the Day screen is open. The night shift
 * card (Housekeeping page) reads the away session this decides at page load, so the heartbeat must
 * not depend on that page being opened. Idempotent: `beginSession` decides once per page load.
 */
export function useAwayHeartbeat(): void {
  useEffect(() => {
    beginSession();
    return startHeartbeat();
  }, []);
}
