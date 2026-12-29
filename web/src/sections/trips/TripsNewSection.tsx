import { useId, useState } from "react";
import type { FormEvent } from "react";

import { addTrip } from "../../api/trips";
import { useAnswered } from "../answered";
import { defineSection } from "../types";
import { TRIPS_ID, tripsRequest } from "./useTrips";

let additions = 0;

function NewTripForm() {
  const id = useId();
  const [, tell] = useAnswered(TRIPS_ID);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [destination, setDestination] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [failed, setFailed] = useState(false);

  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)}>
        New trip
      </button>
    );
  }
  const submit = (e: FormEvent) => {
    e.preventDefault();
    addTrip({ name, destination, start_date: start, end_date: end }).then(
      () => {
        setOpen(false);
        setName("");
        setDestination("");
        setStart("");
        setEnd("");
        setFailed(false);
        tripsRequest.forget();
        tell(`added-${++additions}`); // every trip section asks the hub again
      },
      () => setFailed(true),
    );
  };
  return (
    <form className="trip-form" aria-describedby={failed ? `${id}-failed` : undefined} onSubmit={submit}>
      <input aria-label="Trip name" value={name} onChange={(e) => setName(e.target.value)} required />
      <input aria-label="Destination" value={destination} onChange={(e) => setDestination(e.target.value)} required />
      <input aria-label="Start date" type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
      <input aria-label="End date" type="date" value={end} onChange={(e) => setEnd(e.target.value)} required />
      <button type="submit">Add trip</button>
      {failed && (
        <p id={`${id}-failed`} role="alert">
          Could not add the trip.
        </p>
      )}
    </form>
  );
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini: () => (
    <section className="mini-section" aria-label="New trip">
      <h2 className="mini-title">New trip</h2>
      <NewTripForm />
    </section>
  ),
  Medium: NewTripForm,
  Full: NewTripForm,
});
