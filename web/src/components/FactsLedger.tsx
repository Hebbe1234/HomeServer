import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import { fetchFacts, type Fact, type Facts } from "../api/facts";
import { ADMIN_HREF } from "../route";

/** Where the fact lives: its settings for env facts, the table or module otherwise. */
export function factWhere(f: Fact): string {
  if (f.where === "env" && f.settings.length > 0)
    return `env: ${f.settings.join(", ")}`;
  return f.where_detail ? `${f.where}: ${f.where_detail}` : f.where;
}

/** Admin section "What the hub believes": every assumption, where it lives, when it was last confirmed. */
export default function FactsLedger() {
  const [data, setData] = useState<Facts | null>(null);
  useEffect(() => {
    const c = new AbortController();
    fetchFacts(c.signal).then(setData, () => {
      // Not available (old hub): the section just stays hidden.
    });
    return () => c.abort();
  }, []);
  if (!data) return null;
  return (
    <Fold
      title={"What the hub believes"}
      status={
        data.due_count > 0
          ? `${data.due_count} due for a check`
          : "all confirmed"
      }
      attention={data.due_count > 0}
    >
      <section
        id="facts"
        className="adm-facts"
        aria-label="What the hub believes"
      >
        <p className="adm-sub">
          {data.due_count > 0
            ? `${data.due_count} due for a check.`
            : "Everything is confirmed."}{" "}
          <a href={ADMIN_HREF}>Admin</a>
        </p>
        <ul className="net-list">
          {data.facts.map((f) => (
            <li key={f.key} className="net-item" data-due={f.due}>
              <strong>{f.label}</strong>{" "}
              <span className="adm-sub">
                {f.last_confirmed_at
                  ? `confirmed ${f.last_confirmed_at.slice(0, 10)}`
                  : "never confirmed"}
                {f.due ? " (due)" : ""}
              </span>
              <p className="adm-sub">{factWhere(f)}</p>
              <p className="adm-sub">Used by {f.dependents.join(", ")}</p>
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}
