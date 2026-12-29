import { fetchWhatsOn, type WhatsOn } from "../../api/whatsOn";
import { shared } from "../shared";

export const whatsOnRequest = shared<WhatsOn>(() => fetchWhatsOn());
