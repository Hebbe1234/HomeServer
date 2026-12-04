import type { Light } from "../api/light";

/** One quiet line on short winter days; nothing on long days or when no free slot exists. */
export function LightNote({ light }: { light: Light | null }) {
  if (light === null || light.status !== "slot" || light.text === null) return null;
  return (
    <section className="light-note" aria-label="Light">
      <p className="light-note-text">{light.text}</p>
    </section>
  );
}
