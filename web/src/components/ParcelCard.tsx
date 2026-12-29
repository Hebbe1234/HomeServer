import { isActive, type Parcel } from "../api/parcels";
import { formatDayMonth } from "../format";

interface Props {
  parcels: Parcel[] | null;
  now: Date;
}

/** "On its way": shown only while a parcel is active; out for delivery is highlighted. Taps open /parcels. */
export function ParcelCard({ parcels }: Props) {
  const active = (parcels ?? []).filter(isActive);
  if (active.length === 0) return null;
  const out = active.filter((p) => p.status === "out_for_delivery");
  const etas = active.flatMap((p) => (p.eta ? [p.eta] : [])).sort();
  const soonest = etas[0];
  return (
    <section className="parcels" aria-label="Parcels">
      <h2 className="parcels-heading">
        <a className="parcels-link" href="#/parcels">
          On its way <span className="parcels-count">{active.length}</span> ›
        </a>
      </h2>
      {out.map((p) => (
        <p key={p.id} className="parcels-out">
          {`Out for delivery today: ${p.label || p.tracking_number}`}
        </p>
      ))}
      {soonest && <p className="parcels-eta">Next arrival {formatDayMonth(soonest)}</p>}
    </section>
  );
}
