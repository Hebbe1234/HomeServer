import { useId } from "react";

import type { PersonCard } from "../../api/person";
import { personSection } from "./makeSection";
import { plural } from "./words";

function Body({ card }: { card: PersonCard }) {
  const id = useId();
  return (
    <section className="person-section" aria-labelledby={id}>
      <h2 id={id}>Gift ideas</h2>
      <ul>
        {(card.gift_ideas ?? []).map((idea) => (
          <li key={idea}>{idea}</li>
        ))}
      </ul>
    </section>
  );
}

export default personSection({
  none: "No gift ideas stored",
  title: "Gift ideas",
  has: (card) => (card.gift_ideas ?? []).length > 0,
  Body,
  lines: (card) => {
    const ideas = card.gift_ideas ?? [];
    return [plural(ideas.length, "idea", "ideas"), ...ideas.slice(0, 1)];
  },
});
