import { fetchStandingOrders, type StandingOrders } from "../api/standingOrders";
import { usePolled } from "./usePolled";

export const STANDING_ORDERS_POLL_MS = 60 * 60_000; // the verdicts are written once a night

/** The stored standing-order verdicts, or null until the hub answers. */
export function useStandingOrders(intervalMs: number = STANDING_ORDERS_POLL_MS): StandingOrders | null {
  return usePolled(fetchStandingOrders, intervalMs);
}
