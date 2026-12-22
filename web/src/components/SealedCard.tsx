import { useState } from "react";

import type { Sealed, SealedAction } from "../api/sealed";
import { clockTime, formatDayMonth } from "../format";

interface Props {
  sealed: Sealed | null;
  now: Date;
  /** Guest mode: only the label is shown, never the event or the buttons. */
  guest: boolean;
  onAct: (id: number, action: SealedAction) => Promise<void>;
}

const BUTTONS: { action: SealedAction; label: string }[] = [
  { action: "reveal", label: "Åbn nu" },
  { action: "swap", label: "Byt" },
  { action: "veto", label: "Nej tak" },
];

/** "2 t 15 min" until `revealAt` (the server's moment), or null once it has passed. */
export function countdownText(revealAt: string, now: Date): string | null {
  const minutes = Math.ceil((new Date(revealAt).getTime() - now.getTime()) / 60_000);
  if (!(minutes > 0)) return null;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours === 0) return `${rest} min`;
  return rest === 0 ? `${hours} t` : `${hours} t ${rest} min`;
}

/** This month's sealed evening: masked with a countdown and unseal / swap / veto, then the details. */
export function SealedCard({ sealed, now, guest, onAct }: Props) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  if (sealed === null) return null;

  const act = (action: SealedAction) => {
    setBusy(true);
    setFailed(false);
    onAct(sealed.id, action).then(
      () => setBusy(false),
      () => {
        setBusy(false);
        setFailed(true);
      },
    );
  };

  const event = guest ? undefined : sealed.event;
  const date = formatDayMonth(sealed.date);
  if (event) {
    const start = clockTime(event.starts_at);
    const travel = sealed.travel_seconds != null ? Math.round(sealed.travel_seconds / 60) : null;
    return (
      <section className="sealed-card" aria-labelledby="sealed-title">
        <h2 id="sealed-title" className="sealed-title">
          {event.title}
        </h2>
        <p className="sealed-meta">
          {[date, start, event.venue].filter(Boolean).join(" · ")}
        </p>
        {travel !== null && <p className="sealed-meta">Kørsel: {travel} min</p>}
      </section>
    );
  }

  const countdown = countdownText(sealed.reveal_at, now);
  return (
    <section className="sealed-card sealed-masked" aria-labelledby="sealed-title">
      <h2 id="sealed-title" className="sealed-title">
        {sealed.label}
      </h2>
      <p className="sealed-meta">
        {date}
        {!guest && countdown !== null && ` · åbnes om ${countdown}`}
      </p>
      {!guest && (
        <>
          {failed && (
            <p className="failure" role="alert">
              Det lykkedes ikke. Prøv igen.
            </p>
          )}
          <div className="sealed-actions">
            {BUTTONS.map((b) => (
              <button
                key={b.action}
                type="button"
                disabled={busy || (b.action === "swap" && sealed.alternatives_left === 0)}
                onClick={() => act(b.action)}
              >
                {b.label}
              </button>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
