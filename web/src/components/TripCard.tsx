import type { Trip } from "../api/trips";

/** The card shows from this many days before the start until the trip is over. */
export const TRIP_CARD_DAYS = 60;

/** The next trip that is under way or starts within 60 days; null when there is none. */
export function pickTrip(trips: Trip[] | null): Trip | null {
  if (!trips) return null;
  const next = trips
    .filter((t) => t.status !== "done")
    .sort((a, b) => a.start_date.localeCompare(b.start_date))[0];
  if (!next) return null;
  return next.status === "under_way" || next.days_until <= TRIP_CARD_DAYS ? next : null;
}

function when(trip: Trip): string {
  if (trip.status === "under_way") return "under way";
  if (trip.days_until === 0) return "today";
  if (trip.days_until === 1) return "tomorrow";
  return `in ${trip.days_until} days`;
}

/** Countdown to the next trip with the packing progress. Taps open the trips page. */
export function TripCard({ trip }: { trip: Trip }) {
  return (
    <section className="trip-card" aria-label="Trip">
      <h2 className="trip-card-heading">
        <a className="trip-card-link" href="#/s/trips">
          {trip.name} ›
        </a>
      </h2>
      <p className="trip-card-when">{when(trip)}</p>
      {trip.pack_total > 0 && (
        <p className="trip-card-packed">{`${trip.packed} of ${trip.pack_total} packed`}</p>
      )}
    </section>
  );
}
