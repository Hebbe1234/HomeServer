import type { OfflineCopies, ReadingItem } from "../../api/readingList";

export function isUnread(item: ReadingItem): boolean {
  return !item.archived && item.folder !== "archive";
}

export function savedTime(item: ReadingItem): number {
  return new Date(item.saved_at).getTime();
}

/** "412 of 415 saved, 3 gone since you saved them", or null when nothing was ever saved. */
export function copiesSummary(copies: OfflineCopies): string | null {
  if (copies.total === 0) return null;
  const base = `${copies.saved} of ${copies.total} saved`;
  return copies.rescued > 0 ? `${base}, ${copies.rescued} gone since you saved them` : base;
}
