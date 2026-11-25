import { useState } from "react";

import type { Checkin, CheckinInput } from "../api/checkin";

interface Props {
  /** Today's saved answer, or null when there is none yet. */
  today: Checkin | null;
  save: (input: CheckinInput) => Promise<Checkin>;
}

const SCORES = [1, 2, 3, 4, 5];
const MAX_NOTE = 200;

function ScoreRow({
  label,
  value,
  onPick,
}: {
  label: string;
  value: number | null;
  onPick: (n: number) => void;
}) {
  return (
    <div className="checkin-row" role="radiogroup" aria-label={label}>
      <span className="checkin-label" aria-hidden="true">
        {label}
      </span>
      {SCORES.map((n) => (
        <button
          key={n}
          type="button"
          role="radio"
          aria-checked={value === n}
          aria-label={`${label} ${n}`}
          className={value === n ? "checkin-score checkin-on" : "checkin-score"}
          onClick={() => onPick(n)}
        >
          {n}
        </button>
      ))}
    </div>
  );
}

export function CheckinNote({ today, save }: Props) {
  const [saved, setSaved] = useState<Checkin | null>(today);
  const [editing, setEditing] = useState(today === null);
  const [mood, setMood] = useState<number | null>(today?.mood ?? null);
  const [energy, setEnergy] = useState<number | null>(today?.energy ?? null);
  const [note, setNote] = useState(today?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const submit = () => {
    if (mood === null || energy === null || busy) return;
    const trimmed = note.trim();
    setBusy(true);
    setFailed(false);
    save({ mood, energy, ...(trimmed ? { note: trimmed } : {}) }).then(
      (entry) => {
        setSaved(entry);
        setEditing(false);
        setBusy(false);
      },
      () => {
        setFailed(true); // the input stays; nothing about it is logged
        setBusy(false);
      },
    );
  };

  const startEdit = () => {
    if (saved) {
      setMood(saved.mood);
      setEnergy(saved.energy);
      setNote(saved.note ?? "");
    }
    setFailed(false);
    setEditing(true);
  };

  return (
    <section className="checkin" aria-label="Check-in">
      <h2 className="checkin-heading">How was today?</h2>
      {editing || !saved ? (
        <form
          className="checkin-form"
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
        >
          <ScoreRow label="Mood" value={mood} onPick={setMood} />
          <ScoreRow label="Energy" value={energy} onPick={setEnergy} />
          <input
            className="checkin-note-input"
            type="text"
            aria-label="Note"
            placeholder="A line about it (optional)"
            maxLength={MAX_NOTE}
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
          {failed && (
            <p className="checkin-error" role="alert">
              Could not save. Try again.
            </p>
          )}
          <button
            type="submit"
            className="checkin-save"
            disabled={mood === null || energy === null || busy}
          >
            Save
          </button>
        </form>
      ) : (
        <div className="checkin-answer">
          <p className="checkin-scores">
            Mood {saved.mood}/5 · Energy {saved.energy}/5
          </p>
          {saved.note && <p className="checkin-text">{saved.note}</p>}
          <button type="button" className="checkin-edit" onClick={startEdit}>
            edit
          </button>
        </div>
      )}
    </section>
  );
}
