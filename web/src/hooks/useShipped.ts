import { useState } from "react";

import { dismissShipped, fetchShipped, type Shipped } from "../api/shipped";
import { usePolled } from "./usePolled";

export const SHIPPED_POLL_MS = 60 * 60_000; // the log changes once a week

/** The shipped log plus a `dismiss` that hides the card at once and tells the hub. */
export function useShipped(intervalMs: number = SHIPPED_POLL_MS): {
  shipped: Shipped | null;
  dismiss: () => void;
} {
  const polled = usePolled(fetchShipped, intervalMs);
  // Remember the dismissed week, so a newer week from the hub shows the card again.
  const [hiddenWeek, setHiddenWeek] = useState<string | null>(null);
  const dismiss = () => {
    if (polled?.week == null) return;
    setHiddenWeek(polled.week);
    dismissShipped().catch(() => {});
  };
  const shipped = polled && polled.week === hiddenWeek ? { ...polled, dismissed: true } : polled;
  return { shipped, dismiss };
}
