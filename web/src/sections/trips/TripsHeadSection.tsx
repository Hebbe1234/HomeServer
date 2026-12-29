import { defineSection, type ViewProps } from "../types";
import { TripPicker } from "./TripPicker";
import { countdown, dates, useChosenTrip, type Chosen } from "./useTrips";

function Full({ data }: ViewProps<Chosen>) {
  const trip = data.trip;
  if (!trip) return <p className="empty">No trips yet. Add your first trip.</p>;
  return (
    <>
      <TripPicker chosen={data} />
      <header className="trip-head">
        <h2>{trip.name}</h2>
        <p>
          {trip.destination}, {dates(trip)}
        </p>
        <p className="trip-countdown">{countdown(trip)}</p>
      </header>
    </>
  );
}

function Mini({ data }: ViewProps<Chosen>) {
  const trip = data.trip;
  return (
    <section className="mini-section" aria-label="Next trip">
      <h2 className="mini-title">{trip ? trip.name : "Next trip"}</h2>
      {trip ? (
        <p className="mini-line">
          {trip.destination}, {countdown(trip)}
        </p>
      ) : (
        <p className="mini-line">No trips yet</p>
      )}
    </section>
  );
}

export default defineSection<Chosen>({
  use: () => {
    const chosen = useChosenTrip();
    return { data: chosen, relevant: chosen !== null };
  },
  Mini,
  Medium: Full,
  Full,
});
