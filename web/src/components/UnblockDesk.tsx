import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import { fetchUnblock, type Unblock } from "../api/unblock";

const ISSUES_URL = "https://github.com/Hebbe1234/HomeServer/issues";

/** Admin section "Unblock desk": the few things only the owner can do, best first. Hidden when empty. */
export default function UnblockDesk() {
  const [desk, setDesk] = useState<Unblock | null>(null);

  useEffect(() => {
    const c = new AbortController();
    fetchUnblock(c.signal).then(setDesk, () => {
      // Not available (old hub): the section stays hidden.
    });
    return () => c.abort();
  }, []);

  if (!desk || desk.items.length === 0) return null;
  return (
    <Fold title="Unblock desk" status={`${desk.items.length} waiting on you`} attention>
      <section className="adm-dead unblock-desk" aria-label="Unblock desk">
        <p>{desk.total}</p>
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
              </span>
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}
