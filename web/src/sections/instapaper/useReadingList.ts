import { fetchReadingList, type ReadingList } from "../../api/readingList";
import { usePolled } from "../../hooks/usePolled";
import { shared } from "../shared";

/** The reading list is refreshed this often while a screen with it stays open. */
export const READING_POLL_MS = 15 * 60_000;

let unreadCount = 0;

/** The badge number: unread items, or null when none. Updated whenever the list loads. */
export function instapaperBadgeCount(): number | null {
  return unreadCount > 0 ? unreadCount : null;
}

const request = shared<ReadingList>(async () => {
  const list = await fetchReadingList();
  unreadCount = list.unread_total;
  return list;
});

export const useReadingOutcome = request.useOutcome;

/** The reading list (null until the hub first answers); the Instapaper sections share one request. */
export function useReadingList(): ReadingList | null {
  return usePolled(request.load, READING_POLL_MS);
}
