import type { SunPatch } from "../api/sunPatch";

/** One quiet line when a sunny patch meets a free slot; nothing on grey days or a busy calendar. */
export function SunPatchNote({ sunPatch }: { sunPatch: SunPatch | null }) {
  if (sunPatch === null || sunPatch.text === null) return null;
  return (
    <section className="sun-patch-note" aria-label="Sun patch">
      <p className="sun-patch-note-text">{sunPatch.text}</p>
    </section>
  );
}
