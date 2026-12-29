import { useId } from "react";

import type { PersonCard } from "../../api/person";
import { formatDayMonth } from "../../format";
import { personSection } from "./makeSection";
import { untilText } from "./words";

function Body({ card }: { card: PersonCard }) {
  const id = useId();
  const b = card.birthday;
  if (!b) return null;
  return (
    <section className="person-section" aria-labelledby={id}>
      <h2 id={id}>Birthday</h2>
      <p>
        {formatDayMonth(b.next_date)}, {untilText(b.days_until)}
        {b.turning !== null && `, turns ${b.turning}`}
      </p>
      {b.notes && <p className="person-notes">{b.notes}</p>}
    </section>
  );
}

export default personSection({
  none: "No birthday stored",
  title: "Birthday",
  has: (card) => !!card.birthday,
  Body,
  lines: (card) => (card.birthday ? [`${formatDayMonth(card.birthday.next_date)}, ${untilText(card.birthday.days_until)}`] : []),
});
