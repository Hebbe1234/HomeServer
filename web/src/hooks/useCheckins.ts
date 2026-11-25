import { fetchCheckins, type Checkins } from "../api/checkin";
import { usePolled } from "./usePolled";

export const CHECKIN_POLL_MS = 10 * 60_000;

/** Latest check-ins, or null until the hub has answered. */
export function useCheckins(intervalMs: number = CHECKIN_POLL_MS): Checkins | null {
  return usePolled(fetchCheckins, intervalMs);
}
