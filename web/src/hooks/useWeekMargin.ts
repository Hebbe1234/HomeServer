import { fetchWeekMargin, type WeekMargin } from "../api/weekMargin";
import { usePolled } from "./usePolled";

export const WEEK_MARGIN_POLL_MS = 30 * 60_000; // the calendar changes slowly

/** The week margin, or null until the hub answers. */
export function useWeekMargin(intervalMs: number = WEEK_MARGIN_POLL_MS): WeekMargin | null {
  return usePolled(fetchWeekMargin, intervalMs);
}
