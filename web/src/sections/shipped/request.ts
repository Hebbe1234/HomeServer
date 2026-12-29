import { fetchShippedHistory, type ShippedWeek } from "../../api/shipped";
import { shared } from "../shared";

export const historyRequest = shared<ShippedWeek[]>(() => fetchShippedHistory());
