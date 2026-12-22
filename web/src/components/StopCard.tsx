import { useEffect } from "react";

import type { StopAction } from "../api/stop";

interface Props {
  title: string;
  busy?: boolean;
  error?: string | null;
  onAnswer: (action: StopAction) => void;
  onClose: () => void;
}

/**
 * Shown when a move would become the task's third. Four big buttons: make it smaller, let it go,
 * ask others, or move it anyway. Escape closes it without doing anything.
 */
export function StopCard({ title, busy = false, error = null, onAnswer, onClose }: Props) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.stopPropagation(); // do not also leave the triage page
      onClose();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onClose]);

  const button = (action: StopAction, label: string) => (
    <button
      type="button"
      className="stop-btn"
      disabled={busy}
      onClick={() => onAnswer(action)}
    >
      {label}
    </button>
  );

  return (
    <section className="stop-card" role="dialog" aria-label="Tredje gang">
      <p className="stop-lead">Den er flyttet to gange allerede.</p>
      <h2 className="triage-title">{title}</h2>
      <div className="stop-grid">
        {button("shrink", "Gør den mindre")}
        {button("drop", "Slip den")}
        {button("wait", "Spørg andre")}
        {button("anyway", "Flyt alligevel")}
      </div>
      {error && (
        <p className="failure" role="alert">
          {error}
        </p>
      )}
      <button type="button" className="triage-btn stop-close" onClick={onClose}>
        Luk
      </button>
    </section>
  );
}
