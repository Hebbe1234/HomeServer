import { type CaptureItem, fetchInbox } from "../../api/capture";
import { shared } from "../shared";

/** One request for the section's copies and the page notice. */
export const inboxRequest = shared<CaptureItem[]>(() => fetchInbox());
