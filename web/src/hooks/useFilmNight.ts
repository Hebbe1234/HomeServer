import { fetchFilmNight, type FilmNight } from "../api/filmNight";
import { usePolled } from "./usePolled";

export const FILM_NIGHT_POLL_MS = 30 * 60_000; // cinema programmes and the shelf change slowly

/** The latest film night ideas, or null until they arrive (also when there are none yet). */
export function useFilmNight(intervalMs: number = FILM_NIGHT_POLL_MS): FilmNight | null {
  return usePolled(fetchFilmNight, intervalMs);
}
