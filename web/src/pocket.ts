import type { Pocket } from "./api/pocket";

/** True from `show_from` (inclusive) until `leave_by` (exclusive), and only with items to take. */
export function inPocketWindow(pocket: Pocket | null, now: Date): boolean {
  if (pocket === null || pocket.items.length === 0) return false;
  const from = Date.parse(pocket.show_from);
  const until = Date.parse(pocket.leave_by);
  if (Number.isNaN(from) || Number.isNaN(until)) return false;
  const t = now.getTime();
  return t >= from && t < until;
}
