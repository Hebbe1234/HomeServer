import { useState, type FormEvent } from "react";

import { addPackItem, deletePackItem, setPacked, type TripDetail } from "../../api/trips";
import { defineSection, type ViewProps } from "../types";
import { TripPicker, usePickable } from "./TripPicker";
import { useChosenTrip, useTripDetail, type Chosen } from "./useTrips";

interface Data {
  chosen: Chosen;
  /** Null while a trip just picked is loading. */
  trip: TripDetail | null;
  changed: () => void;
}

function Full({ data }: ViewProps<Data>) {
  return (
    <section aria-label="Packing">
      <TripPicker chosen={data.chosen} />
      <h2>Packing</h2>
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
  const [text, setText] = useState("");
  const packed = trip.pack.filter((i) => i.packed).length;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    addPackItem(trip.id, text).then(() => {
      setText("");
      changed();
    }, () => undefined);
  };
  return (
    <>
      <p>
        {packed} of {trip.pack.length} packed
      </p>
      <ul className="trip-pack">
        {trip.pack.map((i) => (
          <li key={i.id}>
            <label>
              <input
                type="checkbox"
                checked={i.packed}
                onChange={() => setPacked(trip.id, i.id, !i.packed).then(changed, () => undefined)}
              />{" "}
              {i.text}
            </label>{" "}
            <button type="button" aria-label={`Remove ${i.text}`} onClick={() => deletePackItem(trip.id, i.id).then(changed, () => undefined)}>
              Remove
            </button>
          </li>
        ))}
      </ul>
      <form className="trip-form" onSubmit={submit}>
        <input aria-label="New packing item" value={text} onChange={(e) => setText(e.target.value)} required />
        <button type="submit">Add item</button>
      </form>
    </>
  );
}

function Mini({ data }: ViewProps<Data>) {
  if (!data.trip) return null;
  const { pack } = data.trip;
  const left = pack.find((i) => !i.packed);
  return (
    <section className="mini-section" aria-label="Packing list">
      <h2 className="mini-title">Packing</h2>
      <p className="mini-line">
        {pack.filter((i) => i.packed).length} of {pack.length} packed
      </p>
      {left && <p className="mini-line">Still to pack: {left.text}</p>}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const chosen = useChosenTrip();
    const { detail, changed } = useTripDetail(chosen?.trip?.id ?? null);
    // A trip picked here keeps its picker while the trip loads.
    const pickable = usePickable(chosen);
    const relevant = detail !== null || (pickable && chosen?.picked === true);
    return { data: chosen && relevant ? { chosen, trip: detail, changed } : null, relevant };
  },
  Mini,
  Medium: Full,
  Full,
});
