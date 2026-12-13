import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import { formatAge } from "../age";
import { fetchWishLog, type WishLog } from "../api/wishLog";

/** Admin section "Asked but missing": the top gaps of the wish log; hidden when there are none. */
export default function WishGaps() {
  const [data, setData] = useState<WishLog | null>(null);

  useEffect(() => {
    const c = new AbortController();
    fetchWishLog(c.signal).then(setData, () => {
      // Not available (old hub): the section just stays hidden.
    });
    return () => c.abort();
  }, []);

  if (!data || (data.gaps.length === 0 && data.silently_broken.length === 0))
    return null;
  const now = new Date();
  return (
    <Fold
      title={"Asked but missing"}
      status={`${data.gaps.length + data.silently_broken.length} asked but missing`}
      attention={true}
    >
      <section className="adm-dead" aria-label="Asked but missing">
        <p className="adm-sub">
          What was asked of the hub in the last {data.window_days} days that it
          could not give.
        </p>
        <ul className="net-list">
          {data.gaps.map((g) => (
            <li key={`${g.kind}:${g.name}`} className="net-item">
              <strong>
                {g.kind === "search" ? `search "${g.name}"` : g.name}
              </strong>{" "}
              <span className="adm-sub">
                {g.gaps} gaps, last seen {formatAge(g.last_seen, now)} ago
              </span>
            </li>
          ))}
          {data.silently_broken.map((b) => (
            <li key={`broken:${b.name}`} className="net-item">
              <strong>{b.name}</strong>{" "}
              <span className="adm-sub">
                silently broken: never useful in {b.calls} calls
              </span>
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}
