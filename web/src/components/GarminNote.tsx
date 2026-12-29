import type { Garmin, GarminActivity } from "../api/garmin";
import { addDays, isoDate } from "../format";

interface Props {
  garmin: Garmin;
  now: Date;
}

// Garmin type names are snake_case ("virtual_ride"); unknown ones are shown generically the same way.
export function typeLabel(type: string): string {
  const text = type.replace(/_/g, " ").trim();
  return text === "" ? "Activity" : text.charAt(0).toUpperCase() + text.slice(1);
}

function hoursMinutes(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;
}

export function detail(a: GarminActivity): string {
  const parts: string[] = [];
  if (a.distance_m > 0) parts.push(`${(a.distance_m / 1000).toFixed(1)} km`);
  parts.push(hoursMinutes(a.duration_s));
  return parts.join(" · ");
}

/** Today's and yesterday's activities (rows of date + label, so planned sessions could join later), and last night's sleep. */
export function GarminNote({ garmin, now }: Props) {
  const today = isoDate(now);
  const yesterday = addDays(today, -1);
  const rows = garmin.activities
    .map((a) => ({ a, day: isoDate(new Date(a.started_at)) }))
    .filter(({ day }) => day === today || day === yesterday)
    .sort((x, y) => y.a.started_at.localeCompare(x.a.started_at));
  const night = garmin.sleep.length > 0 ? garmin.sleep[garmin.sleep.length - 1] : null;

  if (garmin.as_of === null && garmin.activities.length === 0 && garmin.sleep.length === 0) return null;

  const hours = night?.sleep_hours;
  return (
    <section className={garmin.stale ? "garmin garmin-stale" : "garmin"} aria-label="Garmin">
      <h2 className="garmin-heading">Garmin</h2>
      {rows.length === 0 ? (
        <p className="garmin-empty">No activities</p>
      ) : (
        <ul className="garmin-rows">
          {rows.map(({ a, day }) => (
            <li key={a.id} className="garmin-row">
              <span className="garmin-day">{day === today ? "Today" : "Yesterday"}</span>{" "}
              <span className="garmin-label">{typeLabel(a.type)}</span>{" "}
              <span className="garmin-detail">{detail(a)}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="garmin-sleep">Sleep {hours === null || hours === undefined ? "–" : `${hours.toFixed(1)} h`}</p>
      {garmin.stale && <div className="note note-stale">Garmin: no fresh data</div>}
    </section>
  );
}
