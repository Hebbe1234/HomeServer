import { useCallback } from "react";

import { fetchInboxCount } from "../api/admin";
import { useAdminToken } from "../sections/adminToken";
import { usePolled } from "./usePolled";

export const ADMIN_INBOX_POLL_MS = 5 * 60_000;

/** The inbox count, or null with no token (or a failing guard): the nav then shows no number. */
export function useAdminInbox(): number | null {
  const { token } = useAdminToken();
  // A new function for a new token, so that it asks at once.
  const load = useCallback(
    async (signal: AbortSignal): Promise<number | null> => {
      if (!token) return null;
      try {
        return await fetchInboxCount(signal);
      } catch {
        return null;
      }
    },
    [token],
  );
  const count = usePolled(load, ADMIN_INBOX_POLL_MS);
  return token ? count : null;
}
