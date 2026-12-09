import type { UnusualDay } from "../api/weatherUnusual";

/** The unusual-weather line for one day; nothing on ordinary days. */
export function unusualFor(days: UnusualDay[] | null, day: string | undefined): UnusualDay | null {
  return days?.find((d) => d.day === day) ?? null;
}

/** One quiet line when the day's temperature is far from the norm; nothing otherwise. */
export function UnusualNote({ unusual }: { unusual: UnusualDay | null }) {
  if (unusual === null) return null;
  return (
    <section className="unusual-note" aria-label="Unusual weather">
      <p className="unusual-note-text">{unusual.phrase}</p>
    </section>
  );
}
