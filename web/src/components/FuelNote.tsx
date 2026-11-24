import type { Fuel } from "../api/fuel";
import { FUEL_DAYS } from "../api/fuel";
import { formatAge } from "../age";
import { addDays } from "../format";

interface Props {
  fuel: Fuel | null;
  now: Date;
}

/** Blyfri 95 today, and one column per day for the last two weeks (days not yet recorded stay empty). */
export function FuelNote({ fuel, now }: Props) {
  if (fuel === null) return null;
  const last = fuel.current.day;
  const byDay = new Map(fuel.days.map((d) => [d.day, d.dkk_per_liter]));
  const slots = Array.from({ length: FUEL_DAYS }, (_, i) => addDays(last, i - (FUEL_DAYS - 1)));
  const values = [...byDay.values()];
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  // Petrol moves by a few per cent, so bars from zero would all look alike: the axis starts a
  // little below the cheapest day, and the range is written out below the chart.
  const floor = lo - Math.max(0.5, (hi - lo) / 2);
  const height = (v: number) => (hi > floor ? Math.max(4, ((v - floor) / (hi - floor)) * 100) : 100);
  return (
    <section className="prices" aria-label="Petrol price">
      <div className="prices-now">
        <span className="prices-value">{fuel.current.dkk_per_liter.toFixed(2)}</span>{" "}
        <span className="prices-unit">kr/l</span>
        {values.length > 0 && (
          <span className="prices-range">
            {lo.toFixed(2)}-{hi.toFixed(2)} kr/l
          </span>
        )}
      </div>
      <div className="pc" role="img" aria-label={`Blyfri 95, last ${FUEL_DAYS} days`}>
        <div className="pc-bars">
          {slots.map((day) => {
            const value = byDay.get(day);
            const isLast = day === last;
            return (
              <div
                key={day}
                className={`pc-bar${value === undefined ? " fc-empty" : ""}${isLast ? " pc-now" : ""}`}
                style={{ height: value === undefined ? "3px" : `${height(value)}%` }}
                title={value === undefined ? day : `${day}: ${value.toFixed(2)} kr/l`}
              />
            );
          })}
        </div>
      </div>
      <div className="prices-cheap">Blyfri 95 · {fuel.label}</div>
      {fuel.stale && <div className="note note-stale">Petrol: {formatAge(fuel.as_of, now)} old</div>}
    </section>
  );
}
