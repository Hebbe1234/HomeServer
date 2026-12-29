import { spanLabel, type OverdueRhythm } from "../../api/rhythms";
import { RhythmNote } from "../../components/RhythmNote";
import { useRhythms } from "../../hooks/useRhythms";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { useAnswered } from "../answered";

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
  return <RhythmNote rhythms={data.rhythms} now={data.now} onMuted={data.onMuted} />;
}

export default defineSection<Data>({
  use: () => {
    const rhythms = useRhythms();
    const now = useSectionNow();
    const [muted, onMuted] = useAnswered("rhythms");
    const left = rhythms?.filter((r) => !muted.has(r.key)) ?? null;
    return { data: left ? { rhythms: left, now, onMuted } : null, relevant: left !== null && left.length > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
