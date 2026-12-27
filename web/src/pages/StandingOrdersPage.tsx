import { useEffect, useState } from "react";

import { fetchStandingOrders, type StandingOrder, type StandingOrders } from "../api/standingOrders";
import { SourcePage } from "../components/SourcePage";
import { formatClock } from "../format";
import { useNow } from "../hooks/useNow";

/** The verdict is told by symbol and word, never colour alone. */
export const VERDICT_INFO: Record<string, { symbol: string; label: string }> = {
  armed: { symbol: "✓", label: "armed" },
  waiting_on_stale_source: { symbol: "◐", label: "waiting on a stale source" },
  overdue: { symbol: "!", label: "overdue" },
  orphaned: { symbol: "✕", label: "orphaned" },
};

function verdictInfo(verdict: string): { symbol: string; label: string } {
  return VERDICT_INFO[verdict] ?? { symbol: "?", label: verdict };
}

function when(iso: string | null): string {
  if (iso === null) return "when its data says so";
  const d = new Date(iso);
  return `${d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })} ${formatClock(d)}`;
}

function Row({ o }: { o: StandingOrder }) {
  const v = verdictInfo(o.verdict);
  const body = (
    <>
      <span className="so-text">{o.text}</span>
      <span className="so-when">Next: {when(o.next_fire_at)}</span>
      <span className={`so-badge so-${o.verdict}`}>
        <span aria-hidden="true">{v.symbol}</span> {v.label}
      </span>
    </>
  );
  return (
    <li className="so-row">
      {o.link ? (
        <a className="so-link" href={o.link}>
          {body}
        </a>
      ) : (
        <div className="so-link">{body}</div>
      )}
    </li>
  );
}

/** Everything the hub has promised: text, next time it can fire, and tonight's verdict. */
export default function StandingOrdersPage() {
  const now = useNow();
  const [data, setData] = useState<StandingOrders | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const ctl = new AbortController();
    fetchStandingOrders(ctl.signal)
      .then((d) => {
        setData(d);
        setFailed(false);
      })
      .catch(() => {
        if (!ctl.signal.aborted) setFailed(true);
      });
    return () => ctl.abort();
  }, []);

  return (
    <SourcePage
      label="Standing orders"
      now={now}
      error={failed && data === null}
      empty={data !== null && data.groups.length === 0}
      emptyText="No promises yet"
    >
      {data?.groups.map((g) => (
        <section key={g.kind} className="so-group" aria-label={g.kind}>
          <h2 className="so-kind">{g.kind.replace(/_/g, " ")}</h2>
          <ul className="so-list">
            {g.promises.map((o) => (
              <Row key={o.key} o={o} />
            ))}
          </ul>
        </section>
      ))}
    </SourcePage>
  );
}
