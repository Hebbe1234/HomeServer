import { useEffect } from "react";

/** How long a message about something that was done, or went wrong, stays on a screen. */
export const MESSAGE_MS = 10 * 60_000;

/** Calls `drop` when `message` has been shown that long. `drop` must be stable. */
export function useExpiry(message: string | null, drop: () => void): void {
  useEffect(() => {
    if (message === null) return;
    const timer = setTimeout(drop, MESSAGE_MS);
    return () => clearTimeout(timer);
  }, [message, drop]);
}
