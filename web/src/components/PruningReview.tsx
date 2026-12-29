import { useState } from "react";

import { Fold } from "./Fold";
import { answerPruning, type PruningRow, type Verdict } from "../api/pruning";
import { once } from "../sections/admin/panelStore";
import { pruningStatus, pruningStore, pruningTitle } from "../sections/admin/panelData";

const VERDICTS: Verdict[] = ["keep", "mute", "retire"];

function usage(r: PruningRow): string {
  return r.kind === "source"
    ? `${r.uses} reads, ${r.failed_runs} of ${r.runs} runs failed`
    : `${r.views} views, ${r.actions} actions`;
}

/** Admin section "Pruning review": one row per source and screen with one-tap keep / mute / retire. */
export default function PruningReview() {
  const data = pruningStore.useData(); // not available (old hub, or no admin rights): stays hidden
  const [error, setError] = useState<string | null>(null);

  if (!data || data.rows.length === 0) return null;

  async function answer(row: PruningRow, verdict: Verdict) {
    try {
      await answerPruning(row, verdict);
      pruningStore.change((d) => ({
        ...d,
        rows: d.rows.map((r) => (r.kind === row.kind && r.name === row.name ? { ...r, answer: verdict } : r)),
      }));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the answer");
    }
  }

  return (
    <Fold
      title={pruningTitle(data)}
      status={pruningStatus(data)}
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
                    onClick={() => void once(`pruning:${r.kind}:${r.name}:${v}`, () => answer(r, v))}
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
