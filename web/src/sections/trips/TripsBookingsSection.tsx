import { useState, type FormEvent } from "react";

import { addBooking, deleteBooking, type TripDetail } from "../../api/trips";
import { defineSection, type ViewProps } from "../types";
import { TripPicker } from "./TripPicker";
import { useChosenTrip, useTripDetail, type Chosen } from "./useTrips";

interface Data {
  chosen: Chosen;
  trip: TripDetail;
  changed: () => void;
}

const sorted = (trip: TripDetail) =>
  [...trip.bookings].sort((a, b) => (a.starts_at ?? "9999").localeCompare(b.starts_at ?? "9999"));
const when = (at: string | null) => (at ? at.slice(0, 16).replace("T", " ") : "undated");

function Full({ data }: ViewProps<Data>) {
  const { trip, changed } = data;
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
    <section aria-label="Bookings">
      <TripPicker chosen={data.chosen} />
      <h2>Bookings</h2>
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
    </section>
  );
}

function Mini({ data }: ViewProps<Data>) {
  const list = sorted(data.trip);
  const first = list[0];
  return (
    <section className="mini-section" aria-label="Trip bookings">
      <h2 className="mini-title">Bookings</h2>
      <p className="mini-line">{list.length === 0 ? "No bookings yet" : `${list.length} booked for ${data.trip.name}`}</p>
      {first && (
        <p className="mini-line">
          {when(first.starts_at)} {first.title}
        </p>
      )}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const chosen = useChosenTrip();
    const { detail, changed } = useTripDetail(chosen?.trip?.id ?? null);
    return { data: chosen && detail ? { chosen, trip: detail, changed } : null, relevant: detail !== null };
  },
  Mini,
  Medium: Full,
  Full,
});
