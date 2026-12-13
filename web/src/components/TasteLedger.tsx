import { useCallback, useEffect, useState } from "react";

import { Fold } from "./Fold";
import { AdminError, setTasteStruck } from "../api/admin";
import { fetchTaste, type Taste } from "../api/taste";

function percent(rate: number | null): string {
  return rate === null ? "n/a" : `${Math.round(rate * 100)}%`;
}

/** Admin section "What I have learned about your taste"; hidden until the ledger has any data. */
export default function TasteLedger() {
  const [data, setData] = useState<Taste | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback((signal?: AbortSignal) => {
    return fetchTaste(signal).then(
      (t) => setData(t),
      () => {
        // Not available (old hub or no data): keep what we have; the section stays as it was.
      },
    );
  }, []);

  useEffect(() => {
    const c = new AbortController();
    void load(c.signal);
    return () => c.abort();
  }, [load]);

  const toggle = async (issue: number, struck: boolean) => {
    setBusy(issue);
    setError(null);
    try {
      await setTasteStruck(issue, struck);
      await load();
    } catch (e) {
      setError(
        e instanceof AdminError ? e.message : "Could not update the ledger",
      );
    } finally {
      setBusy(null);
    }
  };

  if (!data || data.recent.length === 0) return null;
  return (
    <Fold
      title={"What I have learned about your taste"}
      status={`${data.themes.length} theme${data.themes.length === 1 ? "" : "s"}`}
      attention={false}
    >
      <section
        className="adm-dead taste-ledger"
        aria-label="What I have learned about your taste"
      >
        <p className="adm-sub">
          How ideas were treated, by theme. Strike a decision out to leave it
          out of the stats.
        </p>
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        <ul className="net-list taste-themes">
          {data.themes.map((t) => (
            <li
              key={t.theme}
              className="net-item taste-theme"
              data-muted={t.too_few}
            >
              <span className="taste-name">{t.theme}</span>
              <span
                className="taste-bar"
                role="img"
                aria-label={`${t.theme} approval ${t.too_few ? "too few to tell" : percent(t.approval_rate)}`}
              >
                <span
                  className="taste-fill"
                  style={{
                    width: `${Math.round((t.approval_rate ?? 0) * 100)}%`,
                  }}
                />
              </span>
              <span className="adm-sub">
                {t.too_few
                  ? `too few (${t.sample_size})`
                  : `${percent(t.approval_rate)} of ${t.sample_size}`}
              </span>
            </li>
          ))}
        </ul>
        <ul className="net-list taste-decisions">
          {data.recent.map((d) => (
            <li
              key={d.issue_number}
              className="net-item taste-decision"
              data-struck={d.struck}
            >
              <div className="taste-text">
                <span
                  className="taste-title"
                  style={
                    d.struck ? { textDecoration: "line-through" } : undefined
                  }
                >
                  {d.issue_number > 0 ? `#${d.issue_number} ` : ""}
                  {d.title}
                </span>
                <span className="adm-sub">
                  {" "}
                  {d.outcome}, waited {d.days_waited}{" "}
                  {d.days_waited === 1 ? "day" : "days"}
                </span>
                {d.owner_quote && (
                  <blockquote className="taste-quote">
                    {d.owner_quote}
                  </blockquote>
                )}
              </div>
              <button
                className="adm-btn"
                type="button"
                aria-pressed={d.struck}
                disabled={busy === d.issue_number}
                onClick={() => void toggle(d.issue_number, !d.struck)}
              >
                {d.struck ? "Restore" : "Strike out"}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}
