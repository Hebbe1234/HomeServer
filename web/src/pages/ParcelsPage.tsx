import { useCallback, useEffect, useState, type FormEvent } from "react";

import { addParcel, deleteParcel, fetchParcels, isActive, type Parcel } from "../api/parcels";
import { SourcePage } from "../components/SourcePage";
import { clockTime, formatDayMonth } from "../format";
import { useNow } from "../hooks/useNow";

const STATUS_WORDS: Record<string, string> = {
  registered: "Registered",
  in_transit: "In transit",
  out_for_delivery: "Out for delivery",
  delivered: "Delivered",
  exception: "Problem with delivery",
  unknown: "Status unknown",
};

function ParcelRow({ parcel, onDelete }: { parcel: Parcel; onDelete: (p: Parcel) => void }) {
  const name = parcel.label || parcel.tracking_number;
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

/** Parcels on their way, a small add form and a folded list of delivered ones. */
export default function ParcelsPage() {
  const now = useNow();
  const [parcels, setParcels] = useState<Parcel[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [number, setNumber] = useState("");
  const [label, setLabel] = useState("");
  const [problem, setProblem] = useState<string | null>(null);

  const refresh = useCallback((signal?: AbortSignal) => {
    return fetchParcels(signal).then(
      (list) => {
        setParcels(list);
        setFailed(false);
      },
      () => {
        if (!signal?.aborted) setFailed(true);
      },
    );
  }, []);

  useEffect(() => {
    const ctl = new AbortController();
    void refresh(ctl.signal);
    return () => ctl.abort();
  }, [refresh]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (number.trim() === "") return;
    try {
      await addParcel(number.trim(), label.trim());
      setNumber("");
      setLabel("");
      setProblem(null);
      await refresh();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Could not add the parcel");
    }
  };

  const remove = async (p: Parcel) => {
    try {
      await deleteParcel(p.id);
      setProblem(null);
      await refresh();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Could not delete the parcel");
    }
  };

  const active = (parcels ?? []).filter(isActive);
  const delivered = (parcels ?? []).filter((p) => !p.archived && p.status === "delivered");

  return (
    <SourcePage label="Parcels" now={now} error={failed && parcels === null}>
      {parcels !== null && (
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
          <form className="parcel-form" onSubmit={submit}>
            <label>
              Tracking number
              <input value={number} onChange={(e) => setNumber(e.target.value)} maxLength={50} />
            </label>
            <label>
              Label
              <input value={label} onChange={(e) => setLabel(e.target.value)} maxLength={200} />
            </label>
            <button type="submit">Add</button>
          </form>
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
      )}
    </SourcePage>
  );
}
