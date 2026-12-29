import { useState, type ComponentType } from "react";

import type { PersonCard } from "../../api/person";
import { defineSection, type AnySection, type ViewProps } from "../types";
import { AskPerson, useOnPersonPage, usePersonCard, usePersonName } from "./subject";

/** What a person section holds: the card, or the question "which person?". */
export interface PersonData {
  name: string | null;
  /** Null when no person is chosen, or when the hub does not know the chosen one. */
  card: PersonCard | null;
  /** Placed away from the Person page: it says whose card it shows, and lets the owner change that. */
  placed: boolean;
  /** The hub could not be asked about the chosen person, and never could. */
  failed?: boolean;
}

interface Part {
  /** Whether the card has something for this section. */
  has: (card: PersonCard) => boolean;
  Body: ComponentType<{ card: PersonCard }>;
  /** Mini text: at most two short lines. */
  lines: (card: PersonCard) => string[];
  /** Said instead, away from the Person page, when the card has nothing for this section. */
  none: string;
  title: string;
}

/** A small button that asks "which person?" again. */
function Change() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="ip-chip" onClick={() => setOpen(!open)}>
        Change
      </button>
      {open && <AskPerson onDone={() => setOpen(false)} />}
    </>
  );
}

/** A section about one person: it asks which one when it is not on the Person page and none was chosen. */
export function personSection(part: Part): AnySection {
  const Body = part.Body;
  function Full({ data: { name, card, placed, failed } }: ViewProps<PersonData>) {
    if (name === null) return <AskPerson />;
    if (card === null && failed) {
      return (
        <div className="person-card">
          <p className="source-error">Could not reach {name}</p>
          <Change />
        </div>
      );
    }
    if (card === null) {
      return (
        <div className="person-card">
          <p className="empty">I do not know {name}</p>
          <AskPerson />
        </div>
      );
    }
    return (
      <div className="person-card">
        {placed && (
          <div className="person-whose">
            <span>{card.name}</span> <Change />
          </div>
        )}
        {part.has(card) ? <Body card={card} /> : <p className="empty">{part.none}</p>}
      </div>
    );
  }
  function Mini({ data: { name, card, placed, failed } }: ViewProps<PersonData>) {
    const lines =
      name === null
        ? ["Choose a person"]
        : card === null
          ? [failed ? `Could not reach ${name}` : `I do not know ${name}`]
          : [card.name, ...(part.has(card) ? part.lines(card) : [part.none])].slice(0, 3);
    return (
      <section className="mini-section" aria-label={part.title}>
        <h2 className="mini-title">{part.title}</h2>
        {lines.map((l) => (
          <p key={l} className="mini-line">
            {l}
          </p>
        ))}
        {placed && name !== null && <Change />}
      </section>
    );
  }
  return defineSection<PersonData>({
    use: () => {
      const name = usePersonName();
      const placed = !useOnPersonPage();
      const { card, loading, failed } = usePersonCard(name);
      // Without a chosen person the section asks.
      if (name === null) return { data: { name, card, placed }, relevant: true };
      // A chosen one can always be changed away from the Person page, also when the hub does not know it.
      const nothing = !loading && card === null;
      const known = card !== null && (placed || part.has(card));
      const relevant = known || (placed && nothing);
      return { data: card || relevant ? { name, card, placed, failed } : null, relevant, showWhenAlways: true };
    },
    Mini,
    Medium: Full,
    Full,
  });
}
