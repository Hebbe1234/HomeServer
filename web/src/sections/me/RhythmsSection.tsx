import { spanLabel, type OverdueRhythm } from "../../api/rhythms";
import { RhythmNote } from "../../components/RhythmNote";
import { useRhythms } from "../../hooks/useRhythms";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { useAnswered } from "../answered";

/** Rhythm keys come round again, and the hub remembers the mute itself: longer than the poll is enough. */
const MUTED_MS = 2 * 60 * 60_000;

interface Data {
  rhythms: OverdueRhythm[];
  now: Date;
  onMuted: (key: string) => void;
}

function Mini({ data: { rhythms, now } }: ViewProps<Data>) {
  const top = rhythms[0];
  if (!top) return null;
  const ago = Math.max(0, Math.round((now.getTime() - Date.parse(`${top.last_seen}T12:00:00`)) / 86_400_000));
  return (
    <section className="mini-section" aria-label="Rhythms">
      <h2 className="mini-title">Overdue</h2>
      <p className="mini-line">{top.title}</p>
      <p className="mini-line">
        last {spanLabel(ago)} ago, usually every {spanLabel(top.typical_days)}
      </p>
      {rhythms.length > 1 && <p className="mini-line">+{rhythms.length - 1} more</p>}
    </section>
  );
}

function Card({ data }: ViewProps<Data>) {
  // The card remembers what it muted itself, so it starts afresh when the list changes.
  const key = data.rhythms.map((r) => r.key).join();
  return <RhythmNote key={key} rhythms={data.rhythms} now={data.now} onMuted={data.onMuted} />;
}

export default defineSection<Data>({
  use: () => {
    const rhythms = useRhythms();
    const now = useSectionNow();
    const [muted, addMuted] = useAnswered("rhythms");
    const onMuted = (key: string) => addMuted(key, MUTED_MS);
    const left = rhythms?.filter((r) => !muted.has(r.key)) ?? null;
    return { data: left ? { rhythms: left, now, onMuted } : null, relevant: left !== null && left.length > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
