import { fetchWeatherUnusual, type UnusualDay } from "../api/weatherUnusual";
import { usePolled } from "./usePolled";

export const UNUSUAL_POLL_MS = 60 * 60_000; // the forecast changes a few times a day

/** The unusual forecast days, or null until the hub answers. */
export function useWeatherUnusual(intervalMs: number = UNUSUAL_POLL_MS): UnusualDay[] | null {
  return usePolled(fetchWeatherUnusual, intervalMs);
}
