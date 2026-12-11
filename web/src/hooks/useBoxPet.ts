import { fetchBoxPet, type BoxPetData } from "../api/boxPet";
import { usePolled } from "./usePolled";

export const BOX_PET_POLL_MS = 5 * 60_000; // the hub collects host metrics every five minutes

/** The box pet's latest good state, or null until one arrives. A failed refetch keeps the old one. */
export function useBoxPet(intervalMs: number = BOX_PET_POLL_MS): BoxPetData | null {
  return usePolled(fetchBoxPet, intervalMs);
}
