import type { PriceHour, PriceWindow } from "../api/prices";

interface Props {
  /** Length of the marked window in hours, for the spoken summary. */
  windowHours?: number;
  hours: PriceHour[];
  current: PriceHour | null;
  window: PriceWindow | null;
}

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** HH:MM as written in the hub's timestamp (home zone), independent of the viewer's zone. */
function clock(iso: string): string {
  return iso.slice(11, 16);
}

function weekday(iso: string): string {
  return WEEKDAYS[new Date(`${iso.slice(0, 10)}T00:00:00Z`).getUTCDay()] ?? "";
}

/** Hourly prices as columns: the current hour in ink, the cheapest window in the accent colour. */
export function PriceChart({ hours, current, window, windowHours = 3 }: Props) {
  if (hours.length === 0) return null;
  const max = Math.max(...hours.map((h) => h.dkk_per_kwh));
  const from = window ? Date.parse(window.start) : null;
  const to = window ? Date.parse(window.end) : null;
  const summary =
    `Electricity price, last ${hours.length} hours` +
    (window ? `, cheapest ${windowHours} h ${clock(window.start)}-${clock(window.end)}` : "");
  return (
    <div className="pc" role="img" aria-label={summary}>
      <div className="pc-bars">
        {hours.map((h, i) => {
          const t = Date.parse(h.start);
          const cheap = from !== null && to !== null && t >= from && t < to;
          const now = current !== null && h.start === current.start;
          const day = i === 0 || h.start.slice(11, 13) === "00" ? weekday(h.start) : null;
          const height = max > 0 ? Math.max(3, (h.dkk_per_kwh / max) * 100) : 3;
          return (
            <div
              key={h.start}
              className={`pc-bar${cheap ? " pc-cheap" : ""}${now ? " pc-now" : ""}`}
              style={{ height: `${height}%` }}
              title={`${clock(h.start)}: ${Math.round(h.dkk_per_kwh * 100)} øre/kWh`}
            >
              {day && <span className={`pc-day${i >= hours.length - 4 ? " pc-day-end" : ""}`}>{day}</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}
