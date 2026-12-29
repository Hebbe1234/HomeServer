import { fetchWhatsOn, type WhatsOn } from "../../api/whatsOn";
import { shared } from "../shared";

export const WHATS_ON_POLL_MS = 30 * 60_000; // programmes change slowly

export const whatsOnRequest = shared<WhatsOn>(() => fetchWhatsOn());
