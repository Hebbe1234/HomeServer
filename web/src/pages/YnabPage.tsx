import { useEffect, useState } from "react";

import { addWish, answerWish } from "../api/coolingOff";
import { fetchInflationLine } from "../api/inflation";
import { fetchSubscriptions, type Subscriptions } from "../api/subscriptions";
import { fetchBudget, formatMoney, type Budget, type BudgetCategory } from "../api/budget";
import { SourcePage } from "../components/SourcePage";
import { WishDrawer } from "../components/WishDrawer";
import { formatDayMonth, isoDate } from "../format";
import { useLumps } from "../hooks/useLumps";
import { useNow } from "../hooks/useNow";
import { useWishes } from "../hooks/useWishes";

const SAVINGS_GROUP = "Opsparing";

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

function CategoryBar({ category: c }: { category: BudgetCategory }) {
  const share = c.budgeted > 0 ? Math.max(0, -c.activity) / c.budgeted : c.overspent ? 1 : 0;
  const pct = Math.min(1, share) * 100;
  return (
    <div className={`goal-bar ynab-bar${c.overspent ? " goal-behind" : ""}`} role="img" aria-label={`${c.name} ${Math.round(share * 100)}% spent`}>
      <div className="goal-fill" style={{ width: `${pct}%` }} />
    </div>
  );
}

/** The YNAB source page: month progress, remaining per category group, accounts and what is due. */
export default function YnabPage() {
  const now = useNow();
  const { wishes, refresh: refreshWishes } = useWishes();
  const lumps = useLumps();
  const [data, setData] = useState<Budget | null>(null);
  const [failed, setFailed] = useState(false);
  const [inflation, setInflation] = useState<string | null>(null);
  const [subs, setSubs] = useState<Subscriptions | null>(null);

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
    // The line is optional: a failure just leaves it out.
    fetchInflationLine(ctl.signal)
      .then(setInflation)
      .catch(() => undefined);
    fetchSubscriptions(ctl.signal)
      .then(setSubs)
      .catch(() => undefined);
    return () => ctl.abort();
  }, []);

  const money = (n: number) => formatMoney(n, data?.currency ?? null);
  // Savings are set aside, not spendable: the hero leaves them out (Grafana keeps the full total).
  const totalLeft =
    data?.groups.reduce((sum, g) => (g.name === SAVINGS_GROUP ? sum : sum + g.remaining), 0) ?? 0;
  const accountsTotal = data?.accounts.reduce((sum, a) => sum + a.balance, 0) ?? 0;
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
          <section className="ynab-hero" aria-label="Left to spend">
            <div className="ynab-hero-label">Left to spend</div>
            <div className={`ynab-hero-amount${totalLeft < 0 ? " ynab-over" : ""}`}>{money(totalLeft)}</div>
          </section>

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

          <div className="ynab-grid">
            <WishDrawer wishes={wishes} today={isoDate(now)} add={addWish} answer={answerWish} refresh={refreshWishes} />
          </div>

          {inflation && (
            <p className="ynab-inflation" aria-label="Personal inflation">
              {inflation}
            </p>
          )}

          {lumps && (
            <p className="ynab-inflation" aria-label="Lumpy months">
              {lumps}
            </p>
          )}

          <div className="ynab-grid">
          {data.groups.map((g) => (
            <section className="ynab-group ynab-card" key={g.name} aria-label={g.name}>
              <h2>
                <span>{g.name}</span>
                <span className="ynab-amount">{money(g.remaining)}</span>
              </h2>
              <ul>
                {g.categories.map((c) => (
                  <li key={c.name} className={c.overspent ? "ynab-cat ynab-over" : "ynab-cat"}>
                    <span className="ynab-row">
                      <span>{c.name}</span>
                      <span className="ynab-amount">{money(c.remaining)}</span>
                    </span>
                    <CategoryBar category={c} />
                  </li>
                ))}
              </ul>
            </section>
          ))}
          </div>

          <div className="ynab-grid">
          <section className="ynab-group ynab-card" aria-label="Accounts">
            <h2>
              <span>Accounts</span>
              <span className="ynab-amount" aria-label="Accounts total">
                {money(accountsTotal)}
              </span>
            </h2>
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

          <section className="ynab-group ynab-card" aria-label="Upcoming">
            <h2>Next 14 days</h2>
            {data.scheduled.length === 0 ? (
              <p className="ynab-none">Nothing scheduled</p>
            ) : (
              <ul>
                {data.scheduled.map((s, i) => (
                  <li key={`${s.date}-${i}`} className={s.amount >= 0 ? "ynab-in" : "ynab-out"}>
                    <span>
                      {formatDayMonth(s.date)} · {s.category ?? "Uncategorised"}
                    </span>
                    <span className="ynab-amount">{money(s.amount)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
          </div>

          <div className="ynab-grid">
            <section className="ynab-group ynab-card" aria-label="Subscriptions">
              <h2>
                <span>Subscriptions</span>
                {subs && subs.items.length > 0 && <span className="ynab-amount">{money(subs.monthly_total)} / month</span>}
              </h2>
              {!subs || subs.items.length === 0 ? (
                <p className="ynab-none">No subscriptions found</p>
              ) : (
                <ul>
                  {subs.items.map((i) => (
                    <li key={i.payee}>
                      <span className="ynab-row">
                        <span>
                          {i.payee}
                          {i.price_changed && i.previous_amount !== null && (
                            <span className="ynab-badge"> price up from {money(i.previous_amount)}</span>
                          )}
                        </span>
                        <span className="ynab-amount">{money(i.amount)}</span>
                      </span>
                      <span className="ynab-sub-meta">
                        next {formatDayMonth(i.next_charge)} · {i.cadence} ·{" "}
                        {i.last_used === "unknown"
                          ? "last used unknown"
                          : i.not_used_in_60_days
                            ? `not used in ${i.unused_days} days`
                            : `last used ${formatDayMonth(i.last_used)}`}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </>
      )}
    </SourcePage>
  );
}
