import type { DayItem } from "../api/today";
import { clockTime } from "../format";

function when(item: DayItem): string {
  return item.group === "all_day" ? "All day" : clockTime(item.start);
}

/** The calm replacement for the task timeline while guest mode is on. */
export function GuestFace({ plan }: { plan: DayItem[] }) {
  return (
    <section className="guest-face" aria-label="Today's plan">
      <h2 className="tomorrow-heading">Coming up</h2>
      {plan.length === 0 ? (
        <p className="empty">Nothing more planned</p>
      ) : (
        <ul className="tomorrow-list">
          {plan.map((item) => (
            <li key={item.id} className="tomorrow-item guest-item">
              <span className="tl-when">{when(item)}</span>
              <span className="tl-title">{item.title}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
