import { fetchLumps } from "../api/lumps";
import { usePolled } from "./usePolled";

export const LUMPS_POLL_MS = 60 * 60_000;

/** The lumpy-month line, or null while loading, on failure, with too little history or when no month is lumpy. */
export function useLumps(intervalMs: number = LUMPS_POLL_MS): string | null {
  const lumps = usePolled(fetchLumps, intervalMs);
  return lumps !== null && lumps.state === "ok" ? lumps.review_line : null;
}
