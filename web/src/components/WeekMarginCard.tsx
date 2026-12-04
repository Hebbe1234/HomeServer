import type { WeekMargin } from "../api/weekMargin";

const SUNDAY = 0;
const THURSDAY = 4;
const SUNDAY_FROM_HOUR = 18;

/** The card is a planning moment: Sunday evening for the week ahead, Thursday for a refresh. */
export function weekMarginDue(now: Date): boolean {
  const day = now.getDay();
  return day === THURSDAY || (day === SUNDAY && now.getHours() >= SUNDAY_FROM_HOUR);
}

/** Minutes as hours with at most one decimal: 90 -> "1.5 h", 180 -> "3 h". */
export function hours(minutes: number): string {
  return `${Math.round(minutes / 6) / 10} h`;
}

function weekday(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short" });
}

/** Whether the card has something to say: only with a verdict (enough calendar history). */
export function hasWeekMargin(margin: WeekMargin | null): margin is WeekMargin {
  return margin !== null && margin.squeezed !== null && margin.baseline_minutes !== null;
}

/**
 * Week ahead: free waking hours per day, the week total against a normal week and, when the week
 * is squeezed, what eats the margin and what is cheapest to drop or move. Shown Sunday evening and
 * Thursday only, and only with a verdict.
 */
export function WeekMarginCard({ margin, now }: { margin: WeekMargin | null; now: Date }) {
  if (!weekMarginDue(now) || !hasWeekMargin(margin) || margin.baseline_minutes === null) return null;
  const tight = margin.squeezed === true;
  return (
    <section className="week-margin" aria-label="Week ahead">
      <p className="week-margin-head">
        {tight ? "Tight week: " : "Week ahead: "}
        {hours(margin.total_minutes)} free, a normal week has {hours(margin.baseline_minutes)}
      </p>
      <ul className="week-margin-days">
        {margin.days.map((d) => (
          <li key={d.day} className={d.day === margin.overloaded_day && tight ? "week-margin-squeeze" : undefined}>
            {weekday(d.day)} {hours(d.free_minutes)}
          </li>
        ))}
      </ul>
      {tight && margin.blockers.length > 0 && (
        <p className="week-margin-line">
          Eating it: {margin.blockers.map((b) => `${b.title} (${weekday(b.day)}, ${hours(b.minutes)})`).join(", ")}
        </p>
      )}
      {tight && margin.candidates.length > 0 && (
        <p className="week-margin-line">
          Could drop or move: {margin.candidates.map((c) => c.title).join(", ")}
        </p>
      )}
    </section>
  );
}
