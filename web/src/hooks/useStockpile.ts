import { addStockpile, fetchStockpile, undoStockpile, type Stockpile } from "../api/stockpile";
import { usePolledWithRefetch } from "./usePolled";

export const STOCKPILE_POLL_MS = 30 * 60_000;

/** The rainy-day stockpile offer (null until known) and add / undo actions that refetch. */
export function useStockpile(intervalMs: number = STOCKPILE_POLL_MS): {
  stockpile: Stockpile | null;
  add: () => Promise<void>;
  undo: () => Promise<void>;
  refetch: () => void;
} {
  const { value, refetch } = usePolledWithRefetch(fetchStockpile, intervalMs);
  const add = async () => {
    await addStockpile();
    refetch();
  };
  const undo = async () => {
    await undoStockpile();
    refetch();
  };
  return { stockpile: value, add, undo, refetch };
}
