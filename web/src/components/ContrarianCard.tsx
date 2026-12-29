import { useId, useState } from "react";

import type { ContrarianPick, ContrarianVerdict } from "../api/contrarian";

interface Props {
  pick: ContrarianPick | null;
  onVerdict: (id: number, verdict: ContrarianVerdict) => Promise<void>;
}

const BUTTONS: { verdict: ContrarianVerdict; label: string }[] = [
  { verdict: "loved", label: "Loved it" },
  { verdict: "fine", label: "Fine" },
  { verdict: "not_for_me", label: "Not for me" },
];

const ANSWER: Record<ContrarianVerdict, string> = {
  loved: "loved it",
  fine: "fine",
  not_for_me: "not for me",
};

function where(availableOn: string): string {
  return availableOn === "jellyfin" ? "in your Jellyfin library" : "on your streaming services";
}

/** One line for the film night section; null once the owner has answered or without a pick. */
export function contrarianLine(pick: ContrarianPick | null): string | null {
  if (pick === null || pick.verdict !== null) return null;
  const year = pick.year != null ? ` (${pick.year})` : "";
  return `Contrarian pick: ${pick.title}${year}, ${where(pick.available_on)}`;
}

/** This month's contrarian film with its one-line reason and a one-tap verdict. */
export function ContrarianCard({ pick, onVerdict }: Props) {
  const [answered, setAnswered] = useState<ContrarianVerdict | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const heading = useId();
  if (pick === null) return null;
  const verdict = answered ?? pick.verdict;

  const answer = (v: ContrarianVerdict) => {
    setBusy(true);
    setFailed(false);
    onVerdict(pick.id, v).then(
      () => {
        setAnswered(v);
        setBusy(false);
      },
      () => {
        setBusy(false);
        setFailed(true);
      },
    );
  };

  return (
    <section className="lib-section contrarian" aria-labelledby={heading}>
      <h2 id={heading}>Contrarian pick</h2>
      <div className="contrarian-body">
        {pick.poster_path ? (
          <img
            className="contrarian-poster"
            src={`https://image.tmdb.org/t/p/w185${pick.poster_path}`}
            alt={pick.title}
            loading="lazy"
          />
        ) : (
          <div className="contrarian-poster contrarian-poster-missing" aria-hidden="true">
            {pick.title}
          </div>
        )}
        <div>
          <h3 className="lib-item-title">
            {pick.title}
            {pick.year != null && <span className="films-year"> ({pick.year})</span>}
          </h3>
          <p>{pick.reason}</p>
          <p className="contrarian-where">Available {where(pick.available_on)}</p>
          {failed && (
            <p className="failure" role="alert">
              Could not save that. Try again.
            </p>
          )}
          {verdict !== null ? (
            <p className="lib-accent">Your verdict: {ANSWER[verdict]}</p>
          ) : (
            <span className="contrarian-actions">
              {BUTTONS.map((b) => (
                <button key={b.verdict} type="button" disabled={busy} onClick={() => answer(b.verdict)}>
                  {b.label}
                </button>
              ))}
            </span>
          )}
        </div>
      </div>
    </section>
  );
}
