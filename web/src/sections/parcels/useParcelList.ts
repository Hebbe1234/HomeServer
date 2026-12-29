import { fetchParcels, type Parcel } from "../../api/parcels";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { PARCELS_POLL_MS } from "../../hooks/useParcels";
import { useCopies } from "../home/copies";

// Module-level so that usePolled's load stays the same function between renders.
function loadParcels(signal: AbortSignal): Promise<Parcel[]> {
  return fetchParcels(signal);
}

/** The id the add form and the list share: an action in one makes every list load again. */
export const PARCELS_LIST_ID = "parcels-list";

/** The parcel list, and a function to call after adding or deleting one. */
export function useParcelList(): { parcels: Parcel[] | null; changed: () => void } {
  const { value, refetch } = usePolledWithRefetch(loadParcels, PARCELS_POLL_MS);
  const changed = useCopies(PARCELS_LIST_ID, refetch);
  return { parcels: value, changed };
}
