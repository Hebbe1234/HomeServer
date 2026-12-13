import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import { fetchFieldWarnings } from "../api/fieldWarnings";

/** Admin section "Quiet failures": sources that still run but whose fields went empty. Hidden when healthy. */
export default function FieldWarnings() {
  const [warnings, setWarnings] = useState<string[]>([]);

  useEffect(() => {
    const c = new AbortController();
    fetchFieldWarnings(c.signal).then(setWarnings, () => {
      // Not available: the section just stays hidden.
    });
    return () => c.abort();
  }, []);

  if (warnings.length === 0) return null;
  return (
    <Fold
      title={"Quiet failures"}
      status={`${warnings.length} quiet failure${warnings.length === 1 ? "" : "s"}`}
      attention={true}
    >
      <section className="adm-dead" aria-label="Quiet failures">
        <p className="adm-sub">
          The source runs, but a field has been mostly empty for days.
        </p>
        <ul className="net-list">
          {warnings.map((w) => (
            <li key={w} className="net-item">
              {w}
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}
