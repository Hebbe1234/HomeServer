import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import { fetchAutopsy, type AutopsyEpic } from "../api/autopsy";

const ORDER = { unused: 0, too_early: 1, keep: 2 } as const;

function oneLine(e: AutopsyEpic): string {
  const key = e.keys.find((k) => k.label === e.label) ?? e.keys[0];
  return key ? key.reason : "no usage data";
}

/** Admin section "Idea autopsy": did a shipped epic earn its place? Read-only, never a retire button. */
export default function IdeaAutopsy() {
  const [rows, setRows] = useState<AutopsyEpic[] | null>(null);

  useEffect(() => {
    const c = new AbortController();
    fetchAutopsy(c.signal).then(setRows, () => {
      // Not available (old hub, or no admin token): the section just stays hidden.
    });
    return () => c.abort();
  }, []);

  if (!rows || rows.length === 0) return null;
  const sorted = [...rows].sort((a, b) => ORDER[a.label] - ORDER[b.label] || a.epic - b.epic);
  const unused = rows.filter((r) => r.label === "unused").length;

  return (
    <Fold title="Idea autopsy" status={unused ? `${unused} unused` : `${rows.length} checked`}>
      <section className="adm-dead" aria-label="Idea autopsy">
        <p className="adm-sub">
          Thirty days after an epic shipped: is its card or tool used? Unused only suggests, nothing is removed.
        </p>
        <ul className="net-list">
          {sorted.map((e) => (
            <li key={e.epic} className="net-item">
              <strong>
                #{e.epic} {e.title}
              </strong>{" "}
              <span className="adm-sub">
                {e.label.replace("_", " ")}: {oneLine(e)}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}
