import type { Commute } from "../../api/commute";
import { CommuteNote, commuteSummary } from "../../components/CommuteNote";
import { useCommute } from "../../hooks/useCommute";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  commute: Commute;
  now: Date;
}

function Card({ data }: ViewProps<Data>) {
  return <CommuteNote commute={data.commute} now={data.now} />;
}

function Mini({ data }: ViewProps<Data>) {
  const summary = commuteSummary(data.commute, data.now);
  if (summary === null) return null;
  return (
    <section className="mini-section" aria-label="Commute">
      <h2 className="mini-title">Commute</h2>
      <p className="mini-line">
        {summary.label} {summary.minutes} min
      </p>
      {summary.state && <p className="mini-line">{summary.state}</p>}
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const commute = useCommute();
    const now = useSectionNow();
    return { data: commute && { commute, now }, relevant: !!commute && commute.directions.length > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
