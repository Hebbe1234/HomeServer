import { fetchFreshStart, postFreshStart, type FreshStartAction, type FreshStartOffer } from "../api/freshStart";
import { usePolledWithRefetch } from "./usePolled";

export const FRESH_START_POLL_MS = 30 * 60_000; // the card lives for a landmark day, no need to poll fast

/** Today's offer (null when none) and an action; after one tap the card is gone. */
export function useFreshStart(intervalMs: number = FRESH_START_POLL_MS): {
  offer: FreshStartOffer | null;
  act: (id: number, action: FreshStartAction) => Promise<void>;
} {
  const { value, refetch } = usePolledWithRefetch(fetchFreshStart, intervalMs);
  const act = async (id: number, action: FreshStartAction) => {
    await postFreshStart(id, action);
    refetch();
  };
  return { offer: value, act };
}
