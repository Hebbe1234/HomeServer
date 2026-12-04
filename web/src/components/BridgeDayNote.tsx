import type { BridgeDays } from "../api/bridgeDays";

/** One quiet line about the best free bridge day in the next eight weeks; nothing when none. */
export function BridgeDayNote({ bridgeDays }: { bridgeDays: BridgeDays | null }) {
  if (bridgeDays === null || bridgeDays.line === null) return null;
  return (
    <section className="bridge-note" aria-label="Bridge day">
      <p className="bridge-note-text">{bridgeDays.line}</p>
    </section>
  );
}
