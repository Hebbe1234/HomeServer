import { useId } from "react";

import type { PersonCard } from "../../api/person";
import { formatDayMonth } from "../../format";
import { personSection } from "./makeSection";

function Body({ card }: { card: PersonCard }) {
  const id = useId();
  return (
    <section className="person-section" aria-labelledby={id}>
      <h2 id={id}>Recent events</h2>
      <ul>
        {(card.recent_events ?? []).map((e) => (
          <li key={`${e.day}-${e.summary}`}>
            {formatDayMonth(e.day)} · {e.summary}
          </li>
        ))}
      </ul>
    </section>
  );
}

export default personSection({
  none: "No recent events",
  title: "Recent events",
  has: (card) => (card.recent_events ?? []).length > 0,
  Body,
  lines: (card) => {
    const e = (card.recent_events ?? [])[0];
    return e ? [`${formatDayMonth(e.day)} · ${e.summary}`] : [];
  },
});
