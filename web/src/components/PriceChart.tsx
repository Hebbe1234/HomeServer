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
  const n = hours.length;
  // One SVG with equal 10-unit slots (9 bar + 1 gap): crispEdges snaps every edge to a device
  // pixel, so no bar gets a half-blended edge column that reads as a lighter grey.
  return (
    <div className="pc" role="img" aria-label={summary}>
      <div className="pc-bars">
        <svg
          className="pc-svg"
          viewBox={`0 0 ${n * 10} 100`}
          preserveAspectRatio="none"
          shapeRendering="crispEdges"
          aria-hidden="true"
        >
          {hours.map((h, i) => {
            const t = Date.parse(h.start);
            const cheap = from !== null && to !== null && t >= from && t < to;
            const now = current !== null && h.start === current.start;
            const height = max > 0 ? Math.max(3, (h.dkk_per_kwh / max) * 100) : 3;
            return (
              <rect
                key={h.start}
                className={`pc-bar${cheap ? " pc-cheap" : ""}${now ? " pc-now" : ""}`}
                x={i * 10}
                y={100 - height}
                width={9}
                height={height}
              >
                <title>{`${clock(h.start)}: ${Math.round(h.dkk_per_kwh * 100)} øre/kWh`}</title>
              </rect>
            );
          })}
        </svg>
        {hours.map((h, i) => {
          if (i !== 0 && h.start.slice(11, 13) !== "00") return null;
          const end = i >= n - 4;
          return (
            <span
              key={h.start}
              className={`pc-day${end ? " pc-day-end" : ""}`}
              style={end ? { right: `${((n - i - 1) / n) * 100}%` } : { left: `${(i / n) * 100}%` }}
            >
              {weekday(h.start)}
            </span>
          );
        })}
      </div>
    </div>
  );
}
