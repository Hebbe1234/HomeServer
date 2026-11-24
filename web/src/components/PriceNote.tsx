import type { Prices } from "../api/prices";
import { formatAge } from "../age";
import { PriceChart } from "./PriceChart";

interface Props {
  prices: Prices | null;
  /** The prices are today's; on another day the note is absent. */
  isToday: boolean;
  now: Date;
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
      {prices.stale && (
        <div className="note note-stale">Prices: {formatAge(prices.as_of, now)} old</div>
      )}
    </section>
  );
}
