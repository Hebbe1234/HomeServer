import { fetchInboxCount, getAdminToken } from "../api/admin";
import { usePolled } from "./usePolled";

export const ADMIN_INBOX_POLL_MS = 5 * 60_000;

/** The inbox count, or null with no token (or a failing guard): the nav then shows no number. */
async function loadInbox(signal: AbortSignal): Promise<number | null> {
  if (!getAdminToken()) return null;
  try {
    return await fetchInboxCount(signal);
  } catch {
    return null;
  }
}

export function useAdminInbox(): number | null {
  return usePolled(loadInbox, ADMIN_INBOX_POLL_MS);
}
