import { useMemo } from "react";

import { formatAge } from "../../age";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { TripPicker } from "./TripPicker";
import { countdown, dates, useChosenTrip, type Chosen } from "./useTrips";

interface Data {
  chosen: Chosen;
  /** When the trip list was last fetched. */
  at: string;
}

function Full({ data: { chosen, at } }: ViewProps<Data>) {
  const now = useSectionNow();
  const trip = chosen.trip;
  const updated = <p className="source-updated">Updated {formatAge(at, now)} ago</p>;
  if (!trip) {
    return (
      <>
        {updated}
        <p className="empty">No trips yet. Add your first trip.</p>
      </>
    );
  }
  return (
    <>
      {updated}
      <TripPicker chosen={chosen} />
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

function Mini({ data }: ViewProps<Data>) {
  const { trip } = data.chosen;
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

export default defineSection<Data>({
  use: () => {
    const chosen = useChosenTrip();
    // Each fetch gives a new list.
    const all = chosen?.all;
    const { at } = useMemo(() => ({ of: all, at: new Date().toISOString() }), [all]);
    return { data: chosen ? { chosen, at } : null, relevant: chosen !== null };
  },
  Mini,
  Medium: Full,
  Full,
});
