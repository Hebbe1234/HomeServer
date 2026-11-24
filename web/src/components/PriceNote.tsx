import type { Prices } from "../api/prices";
import { formatAge } from "../age";
import { PriceChart } from "./PriceChart";

interface Props {
  prices: Prices | null;
  /** The prices are today's; on another day the note is absent. */
  isToday: boolean;
  now: Date;
}

/** HH:MM as written in the hub's timestamp (home zone), independent of the viewer's zone. */
function clock(iso: string): string {
  return iso.slice(11, 16);
}

export function PriceNote({ prices, isToday, now }: Props) {
  if (!isToday || prices === null) return null;
  const { current, cheapest_window: window } = prices;
  if (current === null && window === null) return null;
  return (
    <section className="prices" aria-label="Electricity price">
      {current && (
        <div className="prices-now">
          <span className="prices-value">{Math.round(current.dkk_per_kwh * 100)}</span>{" "}
          <span className="prices-unit">øre/kWh</span>
        </div>
      )}
      <PriceChart
        hours={prices.hours}
        current={current}
        window={window}
        windowHours={prices.window_hours}
      />
      {window && (
        <div className="prices-cheap">
          Cheapest {prices.window_hours} h: {clock(window.start)}-{clock(window.end)}
        </div>
      )}
      {prices.stale && (
        <div className="note note-stale">Prices: {formatAge(prices.as_of, now)} old</div>
      )}
    </section>
  );
}
