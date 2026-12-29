import { useState } from "react";

import { fetchEngagement, restoreCard, retireCard, type Engagement } from "../../api/uiEngagement";
import { Fold } from "../../components/Fold";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useCopies } from "../home/copies";
import { defineSection, type ViewProps } from "../types";
import { once } from "./panelStore";
import { MEDIUM_ROWS, MoreLink, PANEL_POLL_MS, names } from "./panelViews";

interface Data {
  engagement: Engagement;
  /** Retires or restores a card, then every copy asks again. Rejects when the hub refuses. */
  change: (card: string, run: (card: string) => Promise<void>) => Promise<void>;
}

const status = (n: number) => (n > 0 ? `${n} unused` : "none");

function failure(e: unknown): string {
  return e instanceof Error ? e.message : "Something went wrong";
}

function useCardChange(data: Data) {
  const [error, setError] = useState<string | null>(null);
  const change = (card: string, run: (card: string) => Promise<void>) => {
    setError(null);
    data.change(card, run).catch((e: unknown) => setError(failure(e)));
  };
  return { error, change };
}

function Mini({ data }: ViewProps<Data>) {
  const dead = data.engagement.dead;
  return (
    <section className="mini-section" aria-label="Cards nobody uses">
      <h2 className="mini-title">Cards nobody uses</h2>
      <p className="mini-line">{dead.length > 0 ? status(dead.length) : "No unused cards"}</p>
      {dead.length > 0 && <p className="mini-line">{names(dead)}</p>}
    </section>
  );
}

function Medium({ data }: ViewProps<Data>) {
  const { error, change } = useCardChange(data);
  const { dead, retired, cards } = data.engagement;
  const views = new Map(cards.map((c) => [c.card, c.views]));
  return (
    <section className="mini-section" aria-label="Cards nobody uses">
      <h2 className="mini-title">Cards nobody uses</h2>
      {error && (
        <p className="net-error" role="alert">
          {error}
        </p>
      )}
      {dead.length === 0 && <p className="mini-line">No dead cards</p>}
      {dead.slice(0, MEDIUM_ROWS).map((card) => (
        <div key={card} className="mini-line">
          <strong>{card}</strong> <span className="adm-sub">{views.get(card) ?? 0} views, 0 actions</span>{" "}
          <button className="adm-btn" type="button" onClick={() => change(card, retireCard)}>
            Retire this
          </button>
        </div>
      ))}
      {retired.length > 0 && <h3>Retired</h3>}
      {retired.slice(0, MEDIUM_ROWS).map((card) => (
        <div key={card} className="mini-line">
          <strong>{card}</strong>{" "}
          <button className="adm-btn" type="button" onClick={() => change(card, restoreCard)}>
            Restore
          </button>
        </div>
      ))}
      <MoreLink id="dead-cards" label="All cards nobody uses" />
    </section>
  );
}

function Full({ data }: ViewProps<Data>) {
  const { error, change } = useCardChange(data);
  const { engagement } = data;
  const byCard = new Map(engagement.cards.map((c) => [c.card, c]));
  return (
    <Fold title={"Cards nobody uses"} status={status(engagement.dead.length)} attention={engagement.dead.length > 0}>
      <section className="adm-dead" aria-label="Cards nobody uses">
        <p className="adm-sub">
          Seen at least {engagement.min_views} times in {engagement.window_days} days and never acted on.
        </p>
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        {engagement.dead.length === 0 && <p className="empty">No dead cards</p>}
        <ul className="net-list">
          {engagement.dead.map((card) => (
            <li key={card} className="net-item">
              <strong>{card}</strong>{" "}
              <span className="adm-sub">{byCard.get(card)?.views ?? 0} views, 0 actions</span>
              <div className="net-actions">
                <button className="adm-btn" type="button" onClick={() => change(card, retireCard)}>
                  Retire this
                </button>
              </div>
            </li>
          ))}
        </ul>
        {engagement.retired.length > 0 && (
          <>
            <h3>Retired</h3>
            <ul className="net-list">
              {engagement.retired.map((card) => (
                <li key={card} className="net-item">
                  <strong>{card}</strong>
                  <div className="net-actions">
                    <button className="adm-btn" type="button" onClick={() => change(card, restoreCard)}>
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

export default defineSection<Data>({
  use: () => {
    const { value, refetch } = usePolledWithRefetch(fetchEngagement, PANEL_POLL_MS);
    const tellCopies = useCopies("dead-cards", refetch);
    const data: Data | null =
      value === null
        ? null
        : {
            engagement: value,
            change: (card, run) => once(`dead-cards:${card}`, () => run(card).then(tellCopies)),
          };
    // As before: the panel is drawn whenever the hub answers, even with nothing to retire.
    return { data, relevant: value !== null };
  },
  Mini,
  Medium,
  Full,
});
