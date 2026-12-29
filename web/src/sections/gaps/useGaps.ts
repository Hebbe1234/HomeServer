import { fetchGaps, type Gaps } from "../../api/gaps";
import { usePolled } from "../../hooks/usePolled";
import { shared } from "../shared";

export const GAPS_POLL_MS = 30 * 60_000;

const request = shared<Gaps>(() => fetchGaps(90));

export const useGapsOutcome = request.useOutcome;

/** The completeness grid (null until the hub first answers). */
export function useGaps(): Gaps | null {
  return usePolled(request.load, GAPS_POLL_MS);
}
