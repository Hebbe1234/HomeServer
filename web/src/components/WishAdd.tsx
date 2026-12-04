import { useState } from "react";

import type { Wish, WishInput } from "../api/coolingOff";

interface Props {
  add: (input: WishInput) => Promise<Wish>;
  /** Called after the hub stored the item. */
  onAdded: () => void;
}

/** "I want this": a one-line add (name and price) behind a small button. */
export function WishAdd({ add, onAdded }: Props) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const amount = Number(price);
  const valid = name.trim().length > 0 && price.trim() !== "" && Number.isInteger(amount) && amount >= 0;

  if (!open) {
    return (
      <button type="button" className="wish-open" onClick={() => setOpen(true)}>
        I want this
      </button>
    );
  }

  const submit = () => {
    if (!valid || busy) return;
    setBusy(true);
    setFailed(false);
    add({ name: name.trim(), price: amount }).then(
      () => {
        setName("");
        setPrice("");
        setOpen(false);
        setBusy(false);
        onAdded();
      },
      () => {
        setFailed(true); // the input stays so it can be retried
        setBusy(false);
      },
    );
  };

  return (
    <form
      className="wish-form"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <input
        className="wish-input wish-name"
        type="text"
        aria-label="What do you want?"
        placeholder="What do you want?"
        maxLength={120}
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <input
        className="wish-input wish-price"
        type="number"
        inputMode="numeric"
        min={0}
        max={1000000}
        step={1}
        aria-label="Price in kr"
        placeholder="kr"
        value={price}
        onChange={(event) => setPrice(event.target.value)}
      />
      <button type="submit" className="wish-save" disabled={!valid || busy}>
        Park it
      </button>
      {failed && (
        <p className="wish-error" role="alert">
          Could not save. Try again.
        </p>
      )}
    </form>
  );
}
