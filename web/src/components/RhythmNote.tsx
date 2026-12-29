import { useState } from "react";

import { muteRhythm, rhythmLine, type OverdueRhythm } from "../api/rhythms";

interface Props {
  rhythms: OverdueRhythm[] | null;
  now: Date;
  /** Called once the hub has muted a rhythm. */
  onMuted?: (key: string) => void;
}

/** One quiet line for the most overdue rhythm (ratio above 1.3), with a mute action. */
export function RhythmNote({ rhythms, now, onMuted }: Props) {
  const [muted, setMuted] = useState<ReadonlySet<string>>(new Set());
  const [failed, setFailed] = useState(false);
  const top = rhythms?.find((r) => !muted.has(r.key));
  if (!top) return null;
  const mute = () => {
    setFailed(false);
    muteRhythm(top.key).then(
      () => {
        setMuted((old) => new Set(old).add(top.key));
        onMuted?.(top.key);
      },
      () => setFailed(true),
    );
  };
  return (
    <p className="rhythm-note">
      <span>{rhythmLine(top, now)}</span>
      <button type="button" className="rhythm-mute" onClick={mute}>
        Mute
      </button>
      {failed && <span className="rhythm-failed"> Could not mute. Try again.</span>}
    </p>
  );
}
