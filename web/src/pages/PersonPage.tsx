import { useEffect, useState } from "react";

import { fetchPerson, type PersonCard } from "../api/person";
import { formatDayMonth } from "../format";
import { useCardEvents } from "../hooks/useCardEvents";
import { useNow } from "../hooks/useNow";
import { SourcePage } from "../components/SourcePage";

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

function untilText(days: number): string {
  if (days === 0) return "today";
  if (days === 1) return "tomorrow";
  return `in ${days} days`;
}

/** Everything the hub knows about one person. Sections without data are left out entirely. */
export default function PersonPage({ name }: { name: string }) {
  const now = useNow();
  const { ref } = useCardEvents("person");
  const [state, setState] = useState<{
    name: string;
    failed: boolean;
    card: PersonCard | null;
  } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchPerson(name, controller.signal).then(
      (card) => setState({ name, failed: false, card }),
      () => {
        if (!controller.signal.aborted)
          setState({ name, failed: true, card: null });
      },
    );
    return () => controller.abort();
  }, [name]);

  // A result for another name is stale: show nothing until the new one arrives.
  const current = state?.name === name ? state : null;
  const card = current?.card ?? null;
  const events = card?.recent_events ?? [];
  const ideas = card?.gift_ideas ?? [];
  return (
    <div
      className="person-page"
      ref={ref as (el: HTMLDivElement | null) => void}
    >
      <SourcePage
        label={card?.name ?? name}
        now={now}
        error={current?.failed ?? false}
        empty={current !== null && !current.failed && card === null}
        emptyText="The hub does not know this person."
      >
        {card && (
          <div className="person-card">
            {card.aliases.length > 0 && (
              <p className="person-aliases">Also: {card.aliases.join(", ")}</p>
            )}
            {card.birthday && (
              <section className="person-section" aria-label="Birthday">
                <h2>Birthday</h2>
                <p>
                  {formatDayMonth(card.birthday.next_date)},{" "}
                  {untilText(card.birthday.days_until)}
                  {card.birthday.turning !== null &&
                    `, turns ${card.birthday.turning}`}
                </p>
                {card.birthday.notes && (
                  <p className="person-notes">{card.birthday.notes}</p>
                )}
              </section>
            )}
            {ideas.length > 0 && (
              <section className="person-section" aria-label="Gift ideas">
                <h2>Gift ideas</h2>
                <ul>
                  {ideas.map((idea) => (
                    <li key={idea}>{idea}</li>
                  ))}
                </ul>
              </section>
            )}
            {card.circle && (
              <section className="person-section" aria-label="Meetings">
                <h2>Meetings</h2>
                <p>
                  Last seen {formatDayMonth(card.circle.last_seen)},{" "}
                  {plural(card.circle.count, "meeting", "meetings")}, usually
                  every {Math.round(card.circle.typical_gap_days)} days
                  {card.circle.target_gap_days !== null &&
                    ` (target ${card.circle.target_gap_days})`}
                </p>
              </section>
            )}
            {events.length > 0 && (
              <section className="person-section" aria-label="Recent events">
                <h2>Recent events</h2>
                <ul>
                  {events.map((e) => (
                    <li key={`${e.day}-${e.summary}`}>
                      {formatDayMonth(e.day)} · {e.summary}
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        )}
      </SourcePage>
    </div>
  );
}
