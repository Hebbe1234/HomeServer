import { Clock } from "./components/Clock";
import { HubBanner } from "./components/HubBanner";
import { SourceNotes } from "./components/SourceNotes";
import { Timeline } from "./components/Timeline";
import { TomorrowPreview } from "./components/TomorrowPreview";
import { WeatherNote } from "./components/WeatherNote";
import { formatDate, isoDate } from "./format";
import { useAutoReload } from "./hooks/useAutoReload";
import { useNow } from "./hooks/useNow";
import { useToday } from "./hooks/useToday";

export default function App() {
  const { data, error, lastGoodAt } = useToday();
  const now = useNow();
  useAutoReload();
  // Until the hub has answered, show the viewer's own date rather than an empty column.
  const date = formatDate(data?.date ?? isoDate(now));
  const isToday = data?.date === isoDate(now);
  // Without any calendar or task data "nothing planned" would be a claim we cannot back up.
  const noFeed = data && !data.sources.gcal.available && !data.sources.todoist.available;

  return (
    <>
      {error && <HubBanner lastGoodAt={lastGoodAt} />}
      <div className="screen">
        <aside className="side" aria-label="Date and weather">
          <div className="when">
            <div className="date">
              <div className="date-day">
                <span className="date-weekday">{date.weekdayShort}</span> <span>{date.day}</span>
              </div>
              <div className="date-month">{date.month}</div>
            </div>
            <Clock now={now} />
          </div>
          <div className="slot" data-slot="weather">
            {data && <WeatherNote weather={data.weather} isToday={isToday} now={now} />}
          </div>
        </aside>
        <main className="timeline" aria-label="Timeline">
          <div className="slot" data-slot="timeline">
            {data && (isToday || data.items.length > 0) && (
              <Timeline items={data.items} now={now} showNow={isToday} />
            )}
            {data && data.items.length === 0 && !data.in_window && (
              <p className="empty">No data for this day</p>
            )}
            {data && data.items.length === 0 && data.in_window && !noFeed && (
              <p className="empty">Nothing planned</p>
            )}
          </div>
          {data && <TomorrowPreview items={data.tomorrow_preview} />}
          {data && <SourceNotes sources={data.sources} now={now} />}
        </main>
      </div>
    </>
  );
}
