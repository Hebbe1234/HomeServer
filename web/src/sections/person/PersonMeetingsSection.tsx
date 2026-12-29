import { useId } from "react";

import type { PersonCard } from "../../api/person";
import { formatDayMonth } from "../../format";
import { personSection } from "./makeSection";
import { plural } from "./words";

function Body({ card }: { card: PersonCard }) {
  const id = useId();
  const c = card.circle;
  if (!c) return null;
  return (
    <section className="person-section" aria-labelledby={id}>
      <h2 id={id}>Meetings</h2>
      <p>
        Last seen {formatDayMonth(c.last_seen)}, {plural(c.count, "meeting", "meetings")}, usually every{" "}
        {Math.round(c.typical_gap_days)} days
        {c.target_gap_days !== null && ` (target ${c.target_gap_days})`}
      </p>
    </section>
  );
}

export default personSection({
  none: "No meetings yet",
  title: "Meetings",
  has: (card) => !!card.circle,
  Body,
  lines: (card) =>
    card.circle ? [`Last seen ${formatDayMonth(card.circle.last_seen)}`, `Every ${Math.round(card.circle.typical_gap_days)} days`] : [],
});
