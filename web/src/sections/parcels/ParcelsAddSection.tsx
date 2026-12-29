import { useState, type FormEvent } from "react";

import { addParcel } from "../../api/parcels";
import { useAnswered } from "../answered";
import { defineSection } from "../types";
import { PARCELS_LIST_ID, parcelsRequest } from "./useParcelList";

let additions = 0;

function Form() {
  const [, tell] = useAnswered(PARCELS_LIST_ID);
  const [number, setNumber] = useState("");
  const [label, setLabel] = useState("");
  const [problem, setProblem] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (number.trim() === "") return;
    try {
      await addParcel(number.trim(), label.trim());
      setNumber("");
      setLabel("");
      setProblem(null);
      parcelsRequest.forget();
      tell(`added-${++additions}`); // every parcel list asks the hub again
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Could not add the parcel");
    }
  };

  return (
    <>
      <form className="parcel-form" onSubmit={submit}>
        <label>
          Tracking number
          <input value={number} onChange={(e) => setNumber(e.target.value)} maxLength={50} />
        </label>
        <label>
          Label
          <input value={label} onChange={(e) => setLabel(e.target.value)} maxLength={200} />
        </label>
        <button type="submit">Add</button>
      </form>
      {problem && <p role="alert">{problem}</p>}
    </>
  );
}

/** The mini view is a line and a button: the form only once asked for. */
function Mini() {
  const [open, setOpen] = useState(false);
  return (
    <section className="mini-section" aria-label="Follow a parcel">
      <h2 className="mini-title">Follow a parcel</h2>
      {open ? (
        <Form />
      ) : (
        <button type="button" className="ip-chip" onClick={() => setOpen(true)}>
          Add a parcel
        </button>
      )}
    </section>
  );
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini,
  Medium: Form,
  Full: Form,
});
