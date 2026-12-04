import type { Fjord } from "../api/fjord";

/** One quiet line when the fjord is unusually high; nothing when normal, stale or unknown. */
export function FjordNote({ fjord }: { fjord: Fjord | null }) {
  if (fjord === null || fjord.status !== "ok" || !fjord.unusual || fjord.line === null) return null;
  return (
    <section className="fjord-note" aria-label="Fjord">
      <p className="fjord-note-text">{fjord.line}</p>
    </section>
  );
}
