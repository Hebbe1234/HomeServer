import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import {
  answerPruning,
  fetchPruning,
  type PruningReview as Review,
  type PruningRow,
  type Verdict,
} from "../api/pruning";

const VERDICTS: Verdict[] = ["keep", "mute", "retire"];

function usage(r: PruningRow): string {
  return r.kind === "source"
    ? `${r.uses} reads, ${r.failed_runs} of ${r.runs} runs failed`
    : `${r.views} views, ${r.actions} actions`;
}

/** Admin section "Pruning review": one row per source and screen with one-tap keep / mute / retire. */
export default function PruningReview() {
  const [data, setData] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const c = new AbortController();
    fetchPruning(c.signal).then(setData, () => {
      // Not available (old hub, or no admin rights): the section just stays hidden.
    });
    return () => c.abort();
  }, []);

  if (!data || data.rows.length === 0) return null;

  async function answer(row: PruningRow, verdict: Verdict) {
    try {
      await answerPruning(row, verdict);
      setData(
        (d) =>
          d && {
            ...d,
            rows: d.rows.map((r) =>
              r.kind === row.kind && r.name === row.name
                ? { ...r, answer: verdict }
                : r,
            ),
          },
      );
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the answer");
    }
  }

  return (
    <Fold
      title={`Pruning review${data.snapshot.due ? " (due)" : ""}`}
      status={`${data.rows.length} to review`}
      attention={data.snapshot.due}
    >
      <section className="adm-dead" aria-label="Pruning review">
        <p className="adm-sub">
          Last {data.window_days} days. Mute stops showing it, retire files a
          task to remove it. Answer keep to undo a mute.
        </p>
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        <ul className="net-list">
          {data.rows.map((r) => (
            <li key={`${r.kind}:${r.name}`} className="net-item">
              <strong>{r.name}</strong>{" "}
              <span className="adm-sub">
                {r.kind}, {usage(r)}. Suggested {r.verdict} ({r.reason})
              </span>
              <div className="net-actions">
                {VERDICTS.map((v) => (
                  <button
                    key={v}
                    className="adm-btn"
                    type="button"
                    aria-pressed={r.answer === v}
                    aria-label={`${v} ${r.name}`}
                    onClick={() => void answer(r, v)}
                  >
                    {v}
                  </button>
                ))}
              </div>
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}
