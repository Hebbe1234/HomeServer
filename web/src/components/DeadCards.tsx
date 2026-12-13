import { useCallback, useEffect, useState } from "react";

import { Fold } from "./Fold";
import {
  fetchEngagement,
  restoreCard,
  retireCard,
  type Engagement,
} from "../api/uiEngagement";

/** Admin section "Cards nobody uses": dead cards with a Retire button, retired ones with Restore. */
export default function DeadCards() {
  const [data, setData] = useState<Engagement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    const c = new AbortController();
    fetchEngagement(c.signal).then(setData, () => {
      // Not available (old hub): the section just stays hidden.
    });
    return () => c.abort();
  }, [tick]);

  if (!data) return null;
  const byCard = new Map(data.cards.map((c) => [c.card, c]));
  const change = (card: string, run: (card: string) => Promise<void>) => {
    setError(null);
    run(card).then(reload, (e: unknown) =>
      setError(e instanceof Error ? e.message : "Something went wrong"),
    );
  };

  return (
    <Fold
      title={"Cards nobody uses"}
      status={data.dead.length > 0 ? `${data.dead.length} unused` : "none"}
      attention={data.dead.length > 0}
    >
      <section className="adm-dead" aria-label="Cards nobody uses">
        <p className="adm-sub">
          Seen at least {data.min_views} times in {data.window_days} days and
          never acted on.
        </p>
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        {data.dead.length === 0 && <p className="empty">No dead cards</p>}
        <ul className="net-list">
          {data.dead.map((card) => (
            <li key={card} className="net-item">
              <strong>{card}</strong>{" "}
              <span className="adm-sub">
                {byCard.get(card)?.views ?? 0} views, 0 actions
              </span>
              <div className="net-actions">
                <button
                  className="adm-btn"
                  type="button"
                  onClick={() => change(card, retireCard)}
                >
                  Retire this
                </button>
              </div>
            </li>
          ))}
        </ul>
        {data.retired.length > 0 && (
          <>
            <h3>Retired</h3>
            <ul className="net-list">
              {data.retired.map((card) => (
                <li key={card} className="net-item">
                  <strong>{card}</strong>
                  <div className="net-actions">
                    <button
                      className="adm-btn"
                      type="button"
                      onClick={() => change(card, restoreCard)}
                    >
                      Restore
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </Fold>
  );
}
