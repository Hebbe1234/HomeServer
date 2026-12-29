import { fetchSealed, postSealedAction, rateSealed, type Sealed, type SealedAction } from "../api/sealed";
import { usePolledWithRefetch } from "./usePolled";

export const SEALED_POLL_MS = 5 * 60_000;

/** This month's sealed evening (null until known or when none) and an action that refetches. */
export function useSealed(intervalMs: number = SEALED_POLL_MS): {
  sealed: Sealed | null;
  act: (id: number, action: SealedAction) => Promise<void>;
  rate: (id: number, rating: number) => Promise<void>;
  refetch: () => void;
} {
  const { value, refetch } = usePolledWithRefetch(fetchSealed, intervalMs);
  const act = async (id: number, action: SealedAction) => {
    await postSealedAction(id, action);
    refetch();
  };
  const rate = async (id: number, rating: number) => {
    await rateSealed(id, rating);
    refetch();
  };
  return { sealed: value, act, rate, refetch };
}
