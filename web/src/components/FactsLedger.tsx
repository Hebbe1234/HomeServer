import { useEffect, useRef, useState } from "react";

import { Fold } from "./Fold";
import { confirmFact, type Fact } from "../api/facts";
import { ADMIN_HREF } from "../route";
import { factsStatus, factsStore } from "../sections/admin/panelData";
import { markHandled, useHandled } from "../sections/upkeep/handled";

/** Where the fact lives: its settings for env facts, the table or module otherwise. */
export function factWhere(f: Fact): string {
  if (f.where === "env" && f.settings.length > 0)
    return `env: ${f.settings.join(", ")}`;
  return f.where_detail ? `${f.where}: ${f.where_detail}` : f.where;
}

/** Admin section "What the hub believes": every assumption, where it lives, when it was last confirmed. */
export default function FactsLedger() {
  const data = factsStore.useData(); // not available (old hub): the section just stays hidden
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  // A fact confirmed in "Still true?" is asked for again here.
  const handled = Array.from(useHandled())
    .filter((key) => key.startsWith("facts:"))
    .join();
  const seen = useRef(handled);
  useEffect(() => {
    if (seen.current === handled) return;
    seen.current = handled;
    void factsStore.refresh().catch(() => {});
  }, [handled]);
  const confirm = (key: string) => {
    setBusy(key);
    setFailed(null);
    confirmFact(key)
      .then(() => {
        markHandled(`facts:${key}`); // "Still true?" drops it at once
        return factsStore.refresh();
      })
      .catch(() => setFailed(key))
      .finally(() => setBusy(null));
  };
  if (!data) return null;
  return (
    <Fold
      title={"What the hub believes"}
      status={factsStatus(data)}
      attention={data.due_count > 0}
    >
      <section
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
              {f.values.length > 0 ? (
                <ul className="adm-facts-values">
                  {f.values.map((v) => (
                    <li key={v}>{v}</li>
                  ))}
                </ul>
              ) : (
                <p className="adm-sub">Value not shown here: check where it lives.</p>
              )}
              <p className="adm-sub">{factWhere(f)}</p>
              <p className="adm-sub">Used by {f.dependents.join(", ")}</p>
              {failed === f.key && (
                <p className="failure" role="alert">
                  Could not save that. Try again.
                </p>
              )}
              <button
                type="button"
                disabled={busy === f.key}
                aria-label={`Confirm ${f.label}`}
                onClick={() => confirm(f.key)}
              >
                Still true
              </button>
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}
