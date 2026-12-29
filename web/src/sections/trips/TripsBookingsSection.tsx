import { useState, type FormEvent } from "react";

import { addBooking, deleteBooking, type TripDetail } from "../../api/trips";
import { formatClock, isoDate } from "../../format";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { TripPicker, usePickable } from "./TripPicker";
import { useChosenTrip, useTripDetail, type Chosen } from "./useTrips";

interface Data {
  chosen: Chosen;
  /** Null while a trip just picked is loading. */
  trip: TripDetail | null;
  changed: () => void;
  now: Date;
}

const sorted = (trip: TripDetail) =>
  [...trip.bookings].sort((a, b) => (a.starts_at ?? "9999").localeCompare(b.starts_at ?? "9999"));
const when = (at: string | null) => (at ? at.slice(0, 16).replace("T", " ") : "undated");

function Full({ data }: ViewProps<Data>) {
  return (
    <section aria-label="Bookings">
      <TripPicker chosen={data.chosen} />
      <h2>Bookings</h2>
      {data.trip ? (
        // Keyed: what was typed for one trip is not carried to another.
        <Body key={data.trip.id} trip={data.trip} changed={data.changed} />
      ) : (
        <p className="empty">Loading…</p>
      )}
    </section>
  );
}

function Body({ trip, changed }: { trip: TripDetail; changed: () => void }) {
  const [kind, setKind] = useState("flight");
  const [title, setTitle] = useState("");
  const [at, setAt] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    addBooking(trip.id, { kind, title, starts_at: at || undefined }).then(() => {
      setTitle("");
      setAt("");
      changed();
    }, () => undefined);
  };
  return (
    <>
      <ul className="trip-bookings">
        {sorted(trip).map((b) => (
          <li key={b.id} data-testid="booking">
            <span>{when(b.starts_at)}</span> <strong>{b.title}</strong> ({b.kind}
            {b.reference ? `, ${b.reference}` : ""}){" "}
            <button type="button" aria-label={`Remove ${b.title}`} onClick={() => deleteBooking(trip.id, b.id).then(changed, () => undefined)}>
              Remove
            </button>
          </li>
        ))}
      </ul>
      <form className="trip-form" onSubmit={submit}>
        <input aria-label="Booking kind" value={kind} onChange={(e) => setKind(e.target.value)} required />
        <input aria-label="Booking title" value={title} onChange={(e) => setTitle(e.target.value)} required />
        <input aria-label="Booking time" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} />
        <button type="submit">Add booking</button>
      </form>
    </>
  );
}

function Mini({ data }: ViewProps<Data>) {
  const { trip, now } = data;
  if (!trip) return null;
  const list = sorted(trip);
  // The next one from now; else one without a time.
  const stamp = `${isoDate(now)}T${formatClock(now)}`;
  const next = list.find((b) => b.starts_at && b.starts_at.slice(0, 16) >= stamp) ?? list.find((b) => !b.starts_at);
  return (
    <section className="mini-section" aria-label="Trip bookings">
      <h2 className="mini-title">Bookings</h2>
      <p className="mini-line">{list.length === 0 ? "No bookings yet" : `${list.length} booked for ${trip.name}`}</p>
      {next && (
        <p className="mini-line">
          {when(next.starts_at)} {next.title}
        </p>
      )}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const chosen = useChosenTrip();
    const { detail, changed } = useTripDetail(chosen?.trip?.id ?? null);
    const now = useSectionNow();
    // A trip picked here keeps its picker while the trip loads.
    const pickable = usePickable(chosen);
    const relevant = detail !== null || (pickable && chosen?.picked === true);
    return { data: chosen && relevant ? { chosen, trip: detail, changed, now } : null, relevant };
  },
  Mini,
  Medium: Full,
  Full,
});
