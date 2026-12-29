import { useState } from "react";

import { answerDeadSeries, fetchDeadSeries, type DeadSeriesCandidate, type SeriesAnswer } from "../../api/deadSeries";
import { Fold } from "../../components/Fold";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useCopies } from "../home/copies";
import { defineSection, type ViewProps } from "../types";
import { markHandled, useHandled } from "../upkeep/handled";
import { once } from "./panelStore";
import { MEDIUM_ROWS, MoreLink, PANEL_POLL_MS, names } from "./panelViews";

const ANSWERS: { answer: SeriesAnswer; label: string }[] = [
  { answer: "keep", label: "Keep" },
  { answer: "fortnightly", label: "Fortnightly" },
  { answer: "end", label: "End" },
];

interface Data {
  items: DeadSeriesCandidate[];
  /** Posts the answer, then every copy asks again. Rejects when the hub does not take it. */
  answer: (item: DeadSeriesCandidate, choice: SeriesAnswer) => Promise<void>;
}

const status = (n: number) => `${n} going quiet`;
const NOTE = "Fortnightly and End file a task in Todoist; the calendar itself is never changed.";
const goneKey = (id: string) => `dead-series:${id}`;

/** Shows the failed answer in this copy only; the list itself is shared by every copy. */
function useAnswerError(data: Data) {
  const [error, setError] = useState<string | null>(null);
  const answer = (item: DeadSeriesCandidate, choice: SeriesAnswer) => {
    setError(null);
    data.answer(item, choice).catch((e: unknown) => setError(e instanceof Error ? e.message : "Could not save the answer"));
  };
  return { error, answer };
}

function Mini({ data }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Series going quiet">
      <h2 className="mini-title">Series going quiet</h2>
      <p className="mini-line">{status(data.items.length)}</p>
      <p className="mini-line">{names(data.items.map((i) => i.name))}</p>
    </section>
  );
}

function Medium({ data }: ViewProps<Data>) {
  const { error, answer } = useAnswerError(data);
  return (
    <section className="mini-section" aria-label="Series going quiet">
      <h2 className="mini-title">Series going quiet</h2>
      <p className="mini-line">{NOTE}</p>
      {error && (
        <p className="net-error" role="alert">
          {error}
        </p>
      )}
      {data.items.slice(0, MEDIUM_ROWS).map((i) => (
        <div key={i.series_id} className="mini-line">
          <span>{i.evidence}</span>{" "}
          {ANSWERS.map((a) => (
            <button key={a.answer} className="adm-btn" type="button" onClick={() => answer(i, a.answer)}>
              {a.label}
            </button>
          ))}
        </div>
      ))}
      <MoreLink id="dead-series" label="All series going quiet" />
    </section>
  );
}

function Full({ data }: ViewProps<Data>) {
  const { error, answer } = useAnswerError(data);
  return (
    <Fold title={"Series going quiet"} status={status(data.items.length)} attention={true}>
      <section className="adm-dead" aria-label="Series going quiet">
        <p className="adm-sub">{NOTE} Keep leaves it alone for a quarter.</p>
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        <ul className="net-list">
          {data.items.map((i) => (
            <li key={i.series_id} className="net-item">
              <span>{i.evidence}</span>
              <div className="net-actions">
                {ANSWERS.map((a) => (
                  <button key={a.answer} className="adm-btn" type="button" onClick={() => answer(i, a.answer)}>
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

export default defineSection<Data>({
  use: () => {
    const { value, refetch } = usePolledWithRefetch(fetchDeadSeries, PANEL_POLL_MS);
    const tellCopies = useCopies("dead-series", refetch);
    // An answered series goes at once, also when the list cannot be fetched again.
    const gone = useHandled();
    const items = (value ?? []).filter((i) => !gone.has(goneKey(i.series_id)));
    const data: Data | null =
      value === null
        ? null
        : {
            items,
            answer: (item, choice) =>
              once(goneKey(item.series_id), () =>
                answerDeadSeries(item.series_id, choice).then(() => {
                  markHandled(goneKey(item.series_id));
                  tellCopies();
                }),
              ),
          };
    return { data, relevant: items.length > 0 };
  },
  Mini,
  Medium,
  Full,
});
