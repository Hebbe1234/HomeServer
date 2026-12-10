import type { Meter } from "../api/meter";

/** True when the line should show: a usable forecast with a good fit and a line from the hub. */
export function meterVisible(meter: Meter | null): meter is Meter & { line: string } {
  return meter !== null && meter.status === "ok" && meter.weak_fit === false && !!meter.line;
}

/** One quiet line about this month's electricity bill; nothing when it is as usual, weak or failed. */
export function MeterNote({ meter }: { meter: Meter | null }) {
  if (!meterVisible(meter)) return null;
  return (
    <section className="meter-note" aria-label="Electricity">
      <p className="meter-note-text">{meter.line}</p>
    </section>
  );
}
