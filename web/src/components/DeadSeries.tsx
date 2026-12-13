import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import {
  answerDeadSeries,
  fetchDeadSeries,
  type DeadSeriesCandidate,
  type SeriesAnswer,
} from "../api/deadSeries";

const ANSWERS: { answer: SeriesAnswer; label: string }[] = [
  { answer: "keep", label: "Keep" },
  { answer: "fortnightly", label: "Fortnightly" },
  { answer: "end", label: "End" },
];

/** Admin section "Series going quiet": recurring calendar series that are dying, with keep / fortnightly / end. */
export default function DeadSeries() {
  const [items, setItems] = useState<DeadSeriesCandidate[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const c = new AbortController();
    fetchDeadSeries(c.signal).then(setItems, () => {
      // Not available (old hub): the section just stays hidden.
    });
    return () => c.abort();
  }, []);

  if (!items || items.length === 0) return null;

  async function answer(item: DeadSeriesCandidate, choice: SeriesAnswer) {
    try {
      await answerDeadSeries(item.series_id, choice);
      setItems(
        (list) => list && list.filter((i) => i.series_id !== item.series_id),
      );
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the answer");
    }
  }

  return (
    <Fold
      title={"Series going quiet"}
      status={`${items.length} going quiet`}
      attention={true}
    >
      <section className="adm-dead" aria-label="Series going quiet">
        <p className="adm-sub">
          Fortnightly and End file a task in Todoist; the calendar itself is
          never changed. Keep leaves it alone for a quarter.
        </p>
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        <ul className="net-list">
          {items.map((i) => (
            <li key={i.series_id} className="net-item">
              <span>{i.evidence}</span>
              <div className="net-actions">
                {ANSWERS.map((a) => (
                  <button
                    key={a.answer}
                    className="adm-btn"
                    type="button"
                    onClick={() => void answer(i, a.answer)}
                  >
                    {a.label}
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
