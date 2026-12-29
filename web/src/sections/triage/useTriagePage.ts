import { fetchTriage, type Triage } from "../../api/triage";
import { shared } from "../shared";

const request = shared<Triage>(() => fetchTriage());

export const useTriageOutcome = request.useOutcome;
/** The shared request of the page's sections. */
export const triageRequest = request.load;
