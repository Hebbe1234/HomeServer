import { fetchEdition, type Edition } from "../../api/edition";
import { shared } from "../shared";

/** The edition is frozen at 06:30, so asking hourly is plenty. */
export const EDITION_POLL_MS = 60 * 60_000;

/** Null `edition`: it is off, or not built yet. That is an answer, not a failure. */
export interface EditionAnswer {
  edition: Edition | null;
}

const request = shared<EditionAnswer>(async () => ({ edition: await fetchEdition() }));

export const useEditionOutcome = request.useOutcome;
export const editionRequest = request.load;
