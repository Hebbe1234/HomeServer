import { useId, useState } from "react";

import type { Brief } from "../api/brief";

interface Props {
  brief: Brief | null;
}

/** The daily brief's text lines, collapsed to one header row so loading it moves nothing. */
export function BriefCard({ brief }: Props) {
  const [open, setOpen] = useState(false);
  const bodyId = useId();
  const lines = brief ? brief.text.split("\n").filter((line) => line.trim() !== "") : [];
  if (lines.length === 0) return null;

  return (
    <section className="brief" aria-label="Daily brief">
      <button
        type="button"
        className="brief-toggle"
        aria-expanded={open}
        aria-controls={bodyId}
        onClick={() => setOpen(!open)}
      >
        <span>Daily brief</span>
        <span className="brief-chevron" aria-hidden="true">
          {open ? "−" : "+"}
        </span>
      </button>
      <div id={bodyId} className="brief-body" hidden={!open}>
        {lines.map((line, index) => (
          <p key={index}>{line}</p>
        ))}
      </div>
    </section>
  );
}
