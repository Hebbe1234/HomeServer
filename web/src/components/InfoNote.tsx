import { useState } from "react";

/** A source notice tucked behind a small "!" button. */
export function InfoNote({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="info-note">
      <button
        type="button"
        className="info-note-btn"
        aria-label="About this data"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        !
      </button>
      {open && <p className="info-note-text">{text}</p>}
    </div>
  );
}
