import { useState } from "react";

import { dismissPapercut, fetchPapercuts, type Papercut } from "../../api/papercuts";
import { Fold } from "../../components/Fold";
import { formatAge } from "../../age";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useCopies } from "../home/copies";
import { defineSection, type ViewProps } from "../types";
import { MEDIUM_ROWS, MoreLink, PANEL_POLL_MS, names } from "./panelViews";

interface Data {
  items: Papercut[];
  /** Dismisses one, then every copy asks again. Rejects when the hub refuses. */
  dismiss: (id: number) => Promise<void>;
}

const status = (n: number) => `${n} logged`;
const noteOf = (p: Papercut) => p.text ?? "(no note)";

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
          <strong>{noteOf(p)}</strong>{" "}
          <button className="adm-btn" type="button" onClick={() => dismiss(p.id)}>
            Dismiss
          </button>
        </div>
      ))}
      {data.items.length > MEDIUM_ROWS && <MoreLink id="papercuts" label="All papercuts" />}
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
          {data.items.map((p) => {
            const where = [p.screen, p.card].filter(Boolean).join(" / ");
            return (
              <li key={p.id} className="net-item">
                <strong>{noteOf(p)}</strong>{" "}
                <span className="adm-sub">
                  {where ? `${where}, ` : ""}
                  {p.device_kind ? `${p.device_kind}, ` : ""}
                  {formatAge(p.created_at, now)} ago
                </span>{" "}
                <button className="adm-btn" type="button" onClick={() => dismiss(p.id)}>
                  Dismiss
                </button>
              </li>
            );
          })}
        </ul>
      </section>
    </Fold>
  );
}

export default defineSection<Data>({
  use: () => {
    const { value, refetch } = usePolledWithRefetch(fetchPapercuts, PANEL_POLL_MS);
    const tellCopies = useCopies("papercuts", refetch);
    const data: Data | null =
      value === null
        ? null
        : { items: value, dismiss: (id) => dismissPapercut(id).then(tellCopies) };
    return { data, relevant: value !== null && value.length > 0 };
  },
  Mini,
  Medium,
  Full,
});
