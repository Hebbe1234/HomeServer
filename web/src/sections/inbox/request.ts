import { type CaptureItem, fetchInbox } from "../../api/capture";
import { shared } from "../shared";

export const INBOX_POLL_MS = 5 * 60_000;

/** One request for the section's copies and the page notice. */
export const inboxRequest = shared<CaptureItem[]>(() => fetchInbox());
