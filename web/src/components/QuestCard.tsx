import { useState } from "react";

import { formatQuestWhen, questAction, type QuestAction, type QuestItem, type QuestState } from "../api/quest";
import { sourceHref } from "../route";

interface Props {
  state: QuestState | null;
}

/**
 * This period's side quest: the pick with its reasons and the alternative. Accept and Swap act on a
 * proposal; an accepted quest shows its date and a Went tap. The card hides when there is no open
 * quest (nothing fits, expired, or the hub is unreachable).
 */
export function QuestCard({ state }: Props) {
  const [current, setCurrent] = useState<QuestState | null>(state);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  const [seen, setSeen] = useState(state);
  if (seen !== state) {
    // A fresher poll replaces what an earlier tap produced.
    setSeen(state);
    setCurrent(state);
  }

  const quest = current?.quest;
  if (!current || !quest || quest.id === null) return null;
  if (quest.status !== "proposed" && quest.status !== "accepted" && quest.status !== "went") return null;
  const id = quest.id;

  const act = (action: QuestAction) => {
    setFailure(null);
    setBusy(true);
    questAction(id, action).then(
      (next) => {
        setCurrent(next);
        setBusy(false);
      },
      () => {
        setBusy(false);
        setFailure("Could not reach the hub. Try again.");
      },
    );
  };

  return (
    <section className="quest" aria-label="Side quest">
      <h2 className="quest-heading">Side quest</h2>
      <QuestPick item={quest} />
      {quest.status === "proposed" && (
        <>
          <p className="quest-actions">
            <button type="button" disabled={busy} onClick={() => act("accept")}>
              Accept
            </button>
            {quest.can_swap && (
              <button type="button" disabled={busy} onClick={() => act("swap")}>
                Swap
              </button>
            )}
          </p>
          {quest.can_swap && current.alternative && (
            <p className="quest-alt">Or: {current.alternative.title}</p>
          )}
        </>
      )}
      {quest.status === "accepted" && (
        <p className="quest-actions">
          <span className="quest-when">{formatQuestWhen(quest.starts_at)}</span>
          <button type="button" disabled={busy} onClick={() => act("went")}>
            Went
          </button>
        </p>
      )}
      {quest.status === "went" && <p className="quest-stamped">Stamped. Nice one.</p>}
      {failure && (
        <p className="failure" role="alert">
          {failure}
        </p>
      )}
      <a className="quest-link" href={sourceHref("quest")}>
        Quests
      </a>
    </section>
  );
}

function QuestPick({ item }: { item: QuestItem }) {
  return (
    <div className="quest-pick">
      <p className="quest-title">{item.title}</p>
      <p className="quest-meta">
        {[item.venue, formatQuestWhen(item.starts_at)].filter(Boolean).join(" · ")}
      </p>
      {item.reasons.length > 0 && <p className="quest-reasons">{item.reasons.join(". ")}</p>}
    </div>
  );
}
