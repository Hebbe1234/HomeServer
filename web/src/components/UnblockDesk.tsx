import { useCallback, useEffect, useState } from "react";

import { Fold } from "./Fold";
import { markUnblockDone } from "../api/admin";
import { fetchUnblock, type TinkerBlock, type Unblock } from "../api/unblock";

const ISSUES_URL = "https://github.com/Hebbe1234/HomeServer/issues";

function tinkerLine(block: TinkerBlock): string {
  const start = new Date(block.start);
  const end = new Date(block.end);
  const day = start.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "short" });
  const time = (d: Date) => d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return `Tinker hour: ${day}, ${time(start)}-${time(end)}`;
}

/** Admin section "Unblock desk": the few things only the owner can do, best first. Hidden when empty. */
export default function UnblockDesk() {
  const [desk, setDesk] = useState<Unblock | null>(null);
  const [confirming, setConfirming] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback((signal?: AbortSignal) => {
    fetchUnblock(signal).then(setDesk, () => {
      // Not available (old hub): the section stays hidden.
    });
  }, []);

  useEffect(() => {
    const c = new AbortController();
    load(c.signal);
    return () => c.abort();
  }, [load]);

  const done = (number: number) => {
    setBusy(true);
    setError(null);
    markUnblockDone(number).then(
      () => {
        setBusy(false);
        setConfirming(null);
        load();
      },
      (e: unknown) => {
        setBusy(false);
        setError(e instanceof Error ? e.message : "Could not mark it done");
      },
    );
  };

  if (!desk || desk.items.length === 0) return null;
  return (
    <Fold title="Unblock desk" status={`${desk.items.length} waiting on you`} attention>
      <section className="adm-dead unblock-desk" aria-label="Unblock desk">
        <p>{desk.total}</p>
        {desk.tinker_block && <p className="adm-sub">{tinkerLine(desk.tinker_block)}</p>}
        {error && <p role="alert">{error}</p>}
        <ul className="adm-list">
          {desk.items.map((i) => (
            <li key={i.number}>
              <a href={`${ISSUES_URL}/${i.number}`} target="_blank" rel="noreferrer">
                #{i.number}
              </a>{" "}
              {i.title}
              <span className="adm-sub">
                {" "}
                {i.kind === "decision" ? "decision" : "task"}, {i.age_days} days old, about {i.minutes} min
                {i.unlocks.length > 0 && `, unlocks: ${i.unlocks.join("; ")}`}
              </span>{" "}
              {confirming === i.number ? (
                <>
                  <button className="adm-btn" type="button" disabled={busy} onClick={() => done(i.number)}>
                    Confirm done #{i.number}
                  </button>
                  <button className="adm-btn" type="button" disabled={busy} onClick={() => setConfirming(null)}>
                    Not yet
                  </button>
                </>
              ) : (
                <button className="adm-btn" type="button" onClick={() => setConfirming(i.number)}>
                  Done
                </button>
              )}
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}
