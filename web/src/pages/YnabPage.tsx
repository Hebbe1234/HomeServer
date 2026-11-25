import { useEffect, useState } from "react";

import { fetchBudget, formatMoney, type Budget } from "../api/budget";
import { SourcePage } from "../components/SourcePage";
import { formatDayMonth } from "../format";
import { useNow } from "../hooks/useNow";

function Progress({ label, share, over }: { label: string; share: number; over?: boolean }) {
  const pct = Math.max(0, Math.min(1, share)) * 100;
  return (
    <div className="ynab-progress">
      <div className="ynab-progress-label">{label}</div>
      <div className={`goal-bar${over ? " goal-behind" : ""}`} role="img" aria-label={`${label} ${Math.round(share * 100)}%`}>
        <div className="goal-fill" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

/** The YNAB source page: month progress, remaining per category group, accounts and what is due. */
export default function YnabPage() {
  const now = useNow();
  const [data, setData] = useState<Budget | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const ctl = new AbortController();
    fetchBudget(ctl.signal)
      .then((d) => {
        setData(d);
        setFailed(false);
      })
      .catch(() => {
        if (!ctl.signal.aborted) setFailed(true);
      });
    return () => ctl.abort();
  }, []);

  const money = (n: number) => formatMoney(n, data?.currency ?? null);
  const empty = data !== null && data.groups.length === 0 && data.accounts.length === 0;

  return (
    <SourcePage
      label="YNAB"
      updatedAt={data?.as_of}
      now={now}
      stale={data?.stale}
      error={failed && data === null}
      empty={empty}
      emptyText="No budget data yet"
    >
      {data && !empty && (
        <>
          <section className="ynab-month" aria-label="Month progress">
            <Progress label={`Day ${data.day_of_month} of ${data.days_in_month}`} share={data.month_share} />
            {data.spent_share !== null && (
              <Progress
                label={`Spent ${money(data.spent)} of ${money(data.budgeted)}`}
                share={data.spent_share}
                over={data.spent_share > data.month_share}
              />
            )}
          </section>

          {data.groups.map((g) => (
            <section className="ynab-group" key={g.name} aria-label={g.name}>
              <h2>
                <span>{g.name}</span>
                <span className="ynab-amount">{money(g.remaining)}</span>
              </h2>
              <ul>
                {g.categories.map((c) => (
                  <li key={c.name} className={c.overspent ? "ynab-over" : undefined}>
                    <span>{c.name}</span>
                    <span className="ynab-amount">{money(c.remaining)}</span>
                  </li>
                ))}
              </ul>
            </section>
          ))}

          <section className="ynab-group" aria-label="Accounts">
            <h2>Accounts</h2>
            {data.accounts.length === 0 ? (
              <p className="ynab-none">No accounts</p>
            ) : (
              <ul>
                {data.accounts.map((a) => (
                  <li key={a.name}>
                    <span>{a.name}</span>
                    <span className="ynab-amount">{money(a.balance)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="ynab-group" aria-label="Upcoming">
            <h2>Next 14 days</h2>
            {data.scheduled.length === 0 ? (
              <p className="ynab-none">Nothing scheduled</p>
            ) : (
              <ul>
                {data.scheduled.map((s, i) => (
                  <li key={`${s.date}-${i}`}>
                    <span>
                      {formatDayMonth(s.date)} · {s.category ?? "Uncategorised"}
                    </span>
                    <span className="ynab-amount">{money(s.amount)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </SourcePage>
  );
}
