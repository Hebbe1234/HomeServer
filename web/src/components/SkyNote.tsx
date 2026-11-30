import type { SkyTonight } from "../api/sky";

function hhmm(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(iso));
}

/** The same wording as the daily brief's sky line (src/homeserver/sky.py `sky_line`). */
export function skyLine(sky: SkyTonight): string {
  const head =
    sky.kind === "aurora" ? "Aurora chance tonight" : "Clear stars tonight";
  const parts = [
    `${head} ${hhmm(sky.window_start)}-${hhmm(sky.window_end)}`,
    "clear skies",
  ];
  if (sky.moon_set !== null) parts.push(`moon sets ${hhmm(sky.moon_set)}`);
  parts.push(sky.free ? "you are free" : "calendar busy");
  return parts.join(", ");
}

/** One calm line about tonight's sky; renders nothing when the hub has nothing to show. */
export function SkyNote({ sky }: { sky: SkyTonight | null }) {
  if (sky === null) return null;
  return (
    <section className="sky-note" aria-label="Sky tonight">
      <p className="sky-note-text">{skyLine(sky)}</p>
    </section>
  );
}
