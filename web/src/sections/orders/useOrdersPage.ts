import { fetchStandingOrders, type StandingOrders } from "../../api/standingOrders";
import { shared } from "../shared";

export const ORDERS_POLL_MS = 5 * 60_000;

const request = shared<StandingOrders>(() => fetchStandingOrders());

export const useOrdersOutcome = request.useOutcome;
/** The shared request of the page's sections. */
export const ordersRequest = request.load;
