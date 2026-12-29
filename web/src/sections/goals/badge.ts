let behindCount = 0;

/** The badge number: goals that are behind, or null when none. Updated whenever a goals section loads. */
export function goalsBadgeCount(): number | null {
  return behindCount > 0 ? behindCount : null;
}

export function setBehindCount(n: number): void {
  behindCount = n;
}
