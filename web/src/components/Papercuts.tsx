import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import { formatAge } from "../age";
import {
  dismissPapercut,
  fetchPapercuts,
  type Papercut,
} from "../api/papercuts";

/** Admin section "Papercuts": undismissed annoyances with their context; hidden when there are none. */
export default function Papercuts() {
  const [items, setItems] = useState<Papercut[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const c = new AbortController();
    fetchPapercuts(c.signal).then(setItems, () => {
      // Not available (old hub, or no admin rights): the section just stays hidden.
    });
    return () => c.abort();
  }, []);

  if (!items || items.length === 0) return null;
  const now = new Date();

  async function dismiss(id: number) {
    try {
      await dismissPapercut(id);
      setItems((current) => (current ?? []).filter((p) => p.id !== id));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not dismiss");
    }
  }

  return (
    <Fold
      title={"Papercuts"}
      status={`${items.length} logged`}
      attention={false}
    >
      <section className="adm-dead" aria-label="Papercuts">
        <p className="adm-sub">
          Small annoyances logged on the spot, with where they happened.
        </p>
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        <ul className="net-list">
          {items.map((p) => {
            const where = [p.screen, p.card].filter(Boolean).join(" / ");
            return (
              <li key={p.id} className="net-item">
                <strong>{p.text ?? "(no note)"}</strong>{" "}
                <span className="adm-sub">
                  {where ? `${where}, ` : ""}
                  {p.device_kind ? `${p.device_kind}, ` : ""}
                  {formatAge(p.created_at, now)} ago
                </span>{" "}
                <button
                  className="adm-btn"
                  type="button"
                  onClick={() => void dismiss(p.id)}
                >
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
