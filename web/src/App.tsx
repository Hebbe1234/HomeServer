import { formatDate, isoDate } from "./format";
import { useNow } from "./hooks/useNow";
import { useToday } from "./hooks/useToday";

export default function App() {
  const { data } = useToday();
  const now = useNow();
  // Until the hub has answered, show the viewer's own date rather than an empty column.
  const date = formatDate(data?.date ?? isoDate(now));

  return (
    <div className="screen">
      <aside className="side" aria-label="Date and weather">
        <div className="date">
          <div className="date-day">
            <span className="date-weekday">{date.weekdayShort}</span> <span>{date.day}</span>
          </div>
          <div className="date-month">{date.month}</div>
        </div>
        <div className="slot" data-slot="weather" />
      </aside>
      <main className="timeline" aria-label="Timeline">
        <div className="slot" data-slot="timeline" />
      </main>
    </div>
  );
}
