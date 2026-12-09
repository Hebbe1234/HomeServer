import { fetchCircleLine } from "../api/circle";
import { usePolled } from "./usePolled";

export const CIRCLE_POLL_MS = 60 * 60_000;

const off = (): Promise<string | null> => Promise.reject(new Error("circle line is Sunday only"));

/** The Sunday circle line, or null (nothing overdue, not Sunday, not loaded, or the hub failed).
 * Nothing is fetched on other days. */
export function useCircle(sunday: boolean, intervalMs: number = CIRCLE_POLL_MS): string | null {
  return usePolled(sunday ? fetchCircleLine : off, intervalMs);
}
