import { useState } from "react";

import { dismissPapercut, fetchPapercuts, type Papercut } from "../../api/papercuts";
import { Fold } from "../../components/Fold";
import { formatAge } from "../../age";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useCopies } from "../home/copies";
import { defineSection, type ViewProps } from "../types";
import { markHandled, useHandled } from "../upkeep/handled";
import { once } from "./panelStore";
import { MEDIUM_ROWS, MoreLink, PANEL_POLL_MS, names } from "./panelViews";

interface Data {
  items: Papercut[];
  /** Dismisses one, then every copy asks again. Rejects when the hub refuses. */
  dismiss: (id: number) => Promise<void>;
}

const status = (n: number) => `${n} logged`;
const noteOf = (p: Papercut) => p.text ?? "(no note)";
const goneKey = (id: number) => `papercuts:${id}`;

/** Where it happened, on what and how long ago. */
function contextOf(p: Papercut, now: Date): string {
  const where = [p.screen, p.card].filter(Boolean).join(" / ");
  return [where, p.device_kind, `${formatAge(p.created_at, now)} ago`].filter(Boolean).join(", ");
}

function Mini({ data }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Papercuts">
      <h2 className="mini-title">Papercuts</h2>
      <p className="mini-line">{status(data.items.length)}</p>
      <p className="mini-line">{names(data.items.map(noteOf))}</p>
    </section>
  );
}

function Medium({ data }: ViewProps<Data>) {
  const [error, setError] = useState<string | null>(null);
  const dismiss = (id: number) => {
    setError(null);
    data.dismiss(id).catch((e: unknown) => setError(e instanceof Error ? e.message : "Could not dismiss"));
  };
  return (
    <section className="mini-section" aria-label="Papercuts">
      <h2 className="mini-title">Papercuts</h2>
      {error && (
        <p className="net-error" role="alert">
          {error}
        </p>
      )}
      {data.items.slice(0, MEDIUM_ROWS).map((p) => (
        <div key={p.id} className="mini-line">
          <strong>{noteOf(p)}</strong> <span className="adm-sub">{contextOf(p, new Date())}</span>{" "}
          <button className="adm-btn" type="button" onClick={() => dismiss(p.id)}>
            Dismiss
          </button>
        </div>
      ))}
      <MoreLink id="papercuts" label="All papercuts" />
    </section>
  );
}

function Full({ data }: ViewProps<Data>) {
  const [error, setError] = useState<string | null>(null);
  const now = new Date();
  const dismiss = (id: number) => {
    setError(null);
    data.dismiss(id).catch((e: unknown) => setError(e instanceof Error ? e.message : "Could not dismiss"));
  };
  return (
    <Fold title={"Papercuts"} status={status(data.items.length)} attention={false}>
      <section className="adm-dead" aria-label="Papercuts">
        <p className="adm-sub">Small annoyances logged on the spot, with where they happened.</p>
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        <ul className="net-list">
          {data.items.map((p) => (
            <li key={p.id} className="net-item">
              <strong>{noteOf(p)}</strong> <span className="adm-sub">{contextOf(p, now)}</span>{" "}
              <button className="adm-btn" type="button" onClick={() => dismiss(p.id)}>
                Dismiss
              </button>
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}

export default defineSection<Data>({
  use: () => {
    const { value, refetch } = usePolledWithRefetch(fetchPapercuts, PANEL_POLL_MS);
    const tellCopies = useCopies("papercuts", refetch);
    // A dismissed one goes at once, also when the list cannot be fetched again.
    const gone = useHandled();
    const items = (value ?? []).filter((p) => !gone.has(goneKey(p.id)));
    const data: Data | null =
      value === null
        ? null
        : {
            items,
            dismiss: (id) =>
              once(goneKey(id), () =>
                dismissPapercut(id).then(() => {
                  markHandled(goneKey(id));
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
