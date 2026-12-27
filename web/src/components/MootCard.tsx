import { useState } from "react";

import { answerMoot, type MootAnswer } from "../api/moot";
import { useMoot } from "../hooks/useMoot";

/**
 * One card in the evening triage: a task the hub thinks the world has already finished, with the
 * reason. Close completes it, Keep leaves it for good. Renders nothing when there is no suggestion.
 */
export function MootCard() {
  const { moot, refetch } = useMoot();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [answered, setAnswered] = useState<number | null>(null);

  if (!moot || moot.id === answered) return null;

  const answer = (choice: MootAnswer) => {
    setBusy(true);
    setFailure(null);
    answerMoot(moot.id, choice).then(
      () => {
        setBusy(false);
        setAnswered(moot.id);
        refetch();
      },
      (e: unknown) => {
        setBusy(false);
        setFailure(e instanceof Error ? e.message : "Something went wrong");
      },
    );
  };

  return (
    <section className="moot-card" aria-label="Already done?">
      <p className="moot-lead">Er den allerede klaret?</p>
      <h2 className="triage-title">{moot.title}</h2>
      <p className="moot-why">{moot.why}</p>
      <div className="moot-actions">
        <button type="button" className="triage-primary" disabled={busy} onClick={() => answer("close")}>
          Luk
        </button>
        <button type="button" className="triage-btn" disabled={busy} onClick={() => answer("keep")}>
          Behold
        </button>
      </div>
      {failure && (
        <p className="failure" role="alert">
          {failure}
        </p>
      )}
    </section>
  );
}
