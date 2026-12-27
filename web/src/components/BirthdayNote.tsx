import { PersonLink } from "./PersonLink";
import type { Birthday } from "../api/birthdays";

export function dayLabel(daysUntil: number): string {
  if (daysUntil === 0) return "today";
  if (daysUntil === 1) return "tomorrow";
  return `in ${daysUntil} days`;
}

/** Upcoming birthdays; renders nothing when there are none. */
export function BirthdayNote({ birthdays }: { birthdays: Birthday[] }) {
  if (birthdays.length === 0) return null;
  return (
    <section className="birthdays" aria-label="Birthdays">
      <h2 className="birthdays-heading">Birthdays</h2>
      <ul className="birthdays-list">
        {birthdays.map((b) => (
          <li key={`${b.name}-${b.date}`} className="birthday">
            <span className="birthday-when">{dayLabel(b.days_until)}</span>{" "}
            <PersonLink className="birthday-name" name={b.name} />
            {b.turning !== null && <span className="birthday-age"> · turns {b.turning}</span>}
            {b.gift_ideas.length > 0 && <span className="birthday-gift"> · gift idea</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}
