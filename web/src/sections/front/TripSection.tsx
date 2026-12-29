import { TripCard, pickTrip } from "../../components/TripCard";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";
import { tripsRequest, TRIPS_POLL_MS } from "../trips/useTrips";
import type { Trip } from "../../api/trips";

interface Data {
  trip: Trip | null;
}

function Card({ data }: ViewProps<Data>) {
  return data.trip ? <TripCard trip={data.trip} /> : null;
}

function Full(props: ViewProps<Data>) {
  return (
    <>
      <Card {...props} />
      <a className="mini-open" href="#/s/trips">
        Trips page
      </a>
    </>
  );
}

export default defineSection<Data>({
  use: () => {
    const trips = usePolled(tripsRequest.load, TRIPS_POLL_MS);
    const trip = pickTrip(trips);
    return { data: trips ? { trip } : null, relevant: trip !== null };
  },
  Mini: Card,
  Medium: Card,
  Full,
});
