import { useEffect, useState } from "react";

import { fetchStamps, formatQuestDay, type QuestStamps } from "../api/quest";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

export default function QuestsPage() {
  const now = useNow();
  const [data, setData] = useState<QuestStamps | null>(null);
  const [error, setError] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchStamps(controller.signal).then(
      (result) => {
        setData(result);
        setError(false);
        setUpdatedAt(new Date().toISOString());
      },
      () => {
        if (!controller.signal.aborted) setError(true);
      },
    );
    return () => controller.abort();
  }, []);

  return (
    <SourcePage
      label="Quests"
      now={now}
      updatedAt={updatedAt}
      error={error}
      empty={data !== null && data.stamps.length === 0}
      emptyText="No stamps yet. Accept a quest and tap Went afterwards to collect your first."
    >
      {data === null ? null : (
        <>
          <p className="quests-count">
            {data.month_count} this month
          </p>
          <ul className="quests-list">
            {data.stamps.map((s) => (
              <li key={s.id ?? s.title + s.starts_at} className="quests-item">
                <span className="quests-title">{s.title}</span>
                <span className="quests-meta">
                  {formatQuestDay(s.starts_at)} · {s.kind}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </SourcePage>
  );
}
