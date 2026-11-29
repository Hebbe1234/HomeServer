import type { FreshAir } from "../api/freshAir";

/** One quiet line after days indoors; renders nothing below the threshold or without a slot. */
export function FreshAirNote({ freshAir }: { freshAir: FreshAir | null }) {
  if (freshAir === null || freshAir.text === null) return null;
  return (
    <section className="fresh-air" aria-label="Fresh air">
      <p className="fresh-air-text">{freshAir.text}</p>
    </section>
  );
}
