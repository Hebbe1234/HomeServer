import type { Detour } from "../api/detour";

/** The cheapest detour, with the errands of every place in its stop. */
export function bestDetour(detours: Detour[] | null) {
  if (!detours || detours.length === 0) return null;
  const best = detours.reduce((a, b) => (b.extra_minutes < a.extra_minutes ? b : a));
  const tasks: Detour["tasks"] = [];
  detours.filter((d) => best.stop.includes(d.place)).forEach((d) => tasks.push(...d.tasks));
  return { place: best.place, minutes: Math.round(best.extra_minutes), tasks };
}

/** The cheapest detour first; the errands of every place in its stop are counted together. */
export function detourLine(detours: Detour[] | null): string | null {
  const best = bestDetour(detours);
  if (best === null) return null;
  const errands = best.tasks.length;
  const noun = errands === 1 ? "errand" : "errands";
  return `${best.place}: +${best.minutes} min on today's drive home, ${errands} ${noun} in one stop`;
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
