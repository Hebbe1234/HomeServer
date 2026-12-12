import { fetchMealsToday, type MealsToday } from "../api/meals";
import { usePolled } from "./usePolled";

export const MEALS_TODAY_POLL_MS = 30 * 60_000;

/** Tonight's and tomorrow's dinner, or null until the hub answers. */
export function useMealsToday(intervalMs: number = MEALS_TODAY_POLL_MS): MealsToday | null {
  return usePolled(fetchMealsToday, intervalMs);
}
