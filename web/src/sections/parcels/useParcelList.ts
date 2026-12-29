import { fetchParcels, type Parcel } from "../../api/parcels";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useCopies } from "../home/copies";
import { shared } from "../shared";

export const PARCELS_POLL_MS = 10 * 60_000; // the hub itself refreshes parcels every 2 hours

export const parcelsRequest = shared<Parcel[]>(() => fetchParcels());

/** The id the add form and the list share: an action in one makes every list load again. */
export const PARCELS_LIST_ID = "parcels-list";

/** The parcel list, and a function to call after adding or deleting one. */
export function useParcelList(): { parcels: Parcel[] | null; changed: () => void } {
  const { value, refetch } = usePolledWithRefetch(parcelsRequest.load, PARCELS_POLL_MS);
  const tell = useCopies(PARCELS_LIST_ID, refetch);
  const changed = () => {
    parcelsRequest.forget();
    tell();
  };
  return { parcels: value, changed };
}
