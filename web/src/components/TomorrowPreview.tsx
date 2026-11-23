import type { DayItem } from "../api/today";
import { clockTime } from "../format";

const MAX_ITEMS = 3;

function when(item: DayItem): string {
  if (item.group === "all_day") return "All day";
  if (item.group === "timed") return clockTime(item.start);
  return "Anytime"; // a task with a date but no time
}

export function TomorrowPreview({ items }: { items: DayItem[] }) {
  if (items.length === 0) return null;
  return (
    <section className="tomorrow" aria-labelledby="tomorrow-heading">
      <h2 id="tomorrow-heading" className="tomorrow-heading">
        Tomorrow
      </h2>
      <ul className="tomorrow-list">
        {items.slice(0, MAX_ITEMS).map((item) => (
          <li key={`${item.kind}-${item.id}`} className="tomorrow-item" data-kind={item.kind}>
            <span className="tl-when">{when(item)}</span>
            <span className="tl-title">{item.title}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
