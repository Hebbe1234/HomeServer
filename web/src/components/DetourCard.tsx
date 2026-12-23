import type { Detour } from "../api/detour";

/** The cheapest detour first; the errands of every place in its stop are counted together. */
export function detourLine(detours: Detour[] | null): string | null {
  if (!detours || detours.length === 0) return null;
  const best = detours.reduce((a, b) => (b.extra_minutes < a.extra_minutes ? b : a));
  const errands = detours
    .filter((d) => best.stop.includes(d.place))
    .reduce((sum, d) => sum + d.tasks.length, 0);
  const noun = errands === 1 ? "errand" : "errands";
  return `${best.place}: +${Math.round(best.extra_minutes)} min on today's drive home, ${errands} ${noun} in one stop`;
}

/** One quiet card about the errand that costs almost nothing on the drive home; nothing when none. */
export function DetourCard({ detours }: { detours: Detour[] | null }) {
  const line = detourLine(detours);
  if (line === null) return null;
  return (
    <section className="detour-note" aria-label="Detour">
      <p className="detour-note-text">{line}</p>
    </section>
  );
}
