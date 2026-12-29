import type { ComponentType } from "react";

import type { PersonCard } from "../../api/person";
import { defineSection, type AnySection, type ViewProps } from "../types";
import { AskPerson, usePersonCard, usePersonName } from "./subject";

/** What a person section holds: the card, or nothing but the question "which person?". */
export interface PersonData {
  name: string | null;
  card: PersonCard | null;
}

interface Part {
  /** Whether the card has something for this section. */
  has: (card: PersonCard) => boolean;
  Body: ComponentType<{ card: PersonCard }>;
  /** Mini text: at most two short lines. */
  lines: (card: PersonCard) => string[];
  title: string;
}

/** A section about one person: it asks which one when it is not on the Person page and none was chosen. */
export function personSection(part: Part): AnySection {
  const Body = part.Body;
  function Full({ data }: ViewProps<PersonData>) {
    if (data.card === null) return <AskPerson />;
    return <Body card={data.card} />;
  }
  function Mini({ data }: ViewProps<PersonData>) {
    return (
      <section className="mini-section" aria-label={part.title}>
        <h2 className="mini-title">{part.title}</h2>
        {data.card === null ? (
          <p className="mini-line">Choose a person</p>
        ) : (
          [data.card.name, ...part.lines(data.card)].slice(0, 3).map((l) => (
            <p key={l} className="mini-line">
              {l}
            </p>
          ))
        )}
      </section>
    );
  }
  return defineSection<PersonData>({
    use: () => {
      const name = usePersonName();
      const { card } = usePersonCard(name);
      // Without a chosen person the section asks; with one, it says nothing until the card has something.
      if (name === null) return { data: { name, card: null }, relevant: true };
      return { data: card ? { name, card } : null, relevant: card !== null && part.has(card), showWhenAlways: true };
    },
    Mini,
    Medium: Full,
    Full,
  });
}
