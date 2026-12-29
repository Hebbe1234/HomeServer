import { useState } from "react";

import { deleteParcel, isActive, type Parcel } from "../../api/parcels";
import { clockTime, formatDayMonth } from "../../format";
import { defineSection, type ViewProps } from "../types";
import { useParcelList } from "./useParcelList";

const STATUS_WORDS: Record<string, string> = {
  registered: "Registered",
  in_transit: "In transit",
  out_for_delivery: "Out for delivery",
  delivered: "Delivered",
  exception: "Problem with delivery",
  unknown: "Status unknown",
};

interface Data {
  parcels: Parcel[];
  changed: () => void;
}

const nameOf = (p: Parcel) => p.label || p.tracking_number;

function ParcelRow({ parcel, onDelete }: { parcel: Parcel; onDelete: (p: Parcel) => void }) {
  const name = nameOf(parcel);
  return (
    <li className={parcel.status === "out_for_delivery" ? "parcel parcel-out" : "parcel"}>
      <strong className="parcel-label">{name}</strong>{" "}
      <span className="parcel-number">{parcel.label ? parcel.tracking_number : ""}</span>
      <div className="parcel-status">{parcel.status_text || (STATUS_WORDS[parcel.status] ?? parcel.status)}</div>
      {parcel.eta && <div className="parcel-eta">ETA {formatDayMonth(parcel.eta)}</div>}
      {parcel.last_event_at && (
        <div className="parcel-event">
          Last event {formatDayMonth(parcel.last_event_at)} {clockTime(parcel.last_event_at)}
        </div>
      )}
      <button type="button" aria-label={`Delete ${name}`} onClick={() => onDelete(parcel)}>
        Delete
      </button>
    </li>
  );
}

/** Parcels on their way and a folded list of delivered ones. */
function Full({ data }: ViewProps<Data>) {
  const [problem, setProblem] = useState<string | null>(null);
  const active = data.parcels.filter(isActive);
  const delivered = data.parcels.filter((p) => !p.archived && p.status === "delivered");
  const remove = async (p: Parcel) => {
    try {
      await deleteParcel(p.id);
      setProblem(null);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Could not delete the parcel");
    }
    data.changed();
  };
  return (
    <>
      {active.length === 0 ? (
        <p className="empty">No parcels on their way</p>
      ) : (
        <ul className="parcel-list">
          {active.map((p) => (
            <ParcelRow key={p.id} parcel={p} onDelete={remove} />
          ))}
        </ul>
      )}
      {problem && <p role="alert">{problem}</p>}
      {delivered.length > 0 && (
        <details className="parcel-delivered">
          <summary>Delivered ({delivered.length})</summary>
          <ul className="parcel-list">
            {delivered.map((p) => (
              <ParcelRow key={p.id} parcel={p} onDelete={remove} />
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

function Mini({ data }: ViewProps<Data>) {
  const active = data.parcels.filter(isActive);
  const out = active.find((p) => p.status === "out_for_delivery");
  return (
    <section className="mini-section" aria-label="Parcels list">
      <h2 className="mini-title">Parcels</h2>
      <p className="mini-line">{active.length === 0 ? "None on their way" : `${active.length} on their way`}</p>
      {out && <p className="mini-line">Out for delivery: {nameOf(out)}</p>}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const { parcels, changed } = useParcelList();
    return { data: parcels ? { parcels, changed } : null, relevant: parcels !== null };
  },
  Mini,
  Medium: Full,
  Full,
});
