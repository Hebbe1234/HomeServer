import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import { fetchShipClock, type ShipClock } from "../api/shipClock";

/** Admin section "Ship clock": when everything approved lands; amber above a week out. */
export default function ShipClockPanel() {
  const [clock, setClock] = useState<ShipClock | null>(null);

  useEffect(() => {
    const c = new AbortController();
    fetchShipClock(c.signal).then(setClock, () => {
      // Not available (old hub): the section stays hidden.
    });
    return () => c.abort();
  }, []);

  if (!clock || clock.status === "not_enough_data") return null;
  return (
    <Fold
      title={"Ship clock"}
      status={clock.amber ? "over a week out" : "on track"}
      attention={clock.amber}
    >
      <section
        className="adm-dead ship-clock"
        aria-label="Ship clock"
        data-amber={clock.amber}
      >
        <p
          style={
            clock.amber ? { color: "#b45309", fontWeight: 600 } : undefined
          }
        >
          {clock.amber ? "Over a week out: " : ""}
          {clock.message}
        </p>
        {clock.hint && <p className="adm-sub">{clock.hint}</p>}
      </section>
    </Fold>
  );
}
