import { fetchWeather } from "../api/weather";
import type { Weather } from "../api/today";
import { usePolled } from "./usePolled";

export const WEATHER_POLL_MS = 5 * 60_000;

/** Today's weather for the sidebar, whichever day the list shows. Null until one arrives. */
export function useWeather(intervalMs: number = WEATHER_POLL_MS): Weather | null {
  return usePolled(fetchWeather, intervalMs);
}
