import { useId, useState, type FormEvent } from "react";

import { addParcel } from "../../api/parcels";
import { useAnswered } from "../answered";
import { defineSection } from "../types";
import { PARCELS_LIST_ID, parcelsRequest } from "./useParcelList";

let additions = 0;

function Form() {
  const id = useId();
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
        <label htmlFor={`${id}-number`}>Tracking number</label>
        <input id={`${id}-number`} value={number} onChange={(e) => setNumber(e.target.value)} maxLength={50} />
        <label htmlFor={`${id}-label`}>Label</label>
        <input id={`${id}-label`} value={label} onChange={(e) => setLabel(e.target.value)} maxLength={200} />
        <button type="submit">Add</button>
      </form>
      {problem && <p role="alert">{problem}</p>}
    </>
  );
}

export default defineSection<true>({
  use: () => ({ data: true, relevant: true }),
  Mini: () => (
    <section className="mini-section" aria-label="Follow a parcel">
      <h2 className="mini-title">Follow a parcel</h2>
      <Form />
    </section>
  ),
  Medium: Form,
  Full: Form,
});
