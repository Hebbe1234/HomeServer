import type { Moot } from "../../api/moot";
import { MootCard } from "../../components/MootCard";
import { useMoot } from "../../hooks/useMoot";
import { useCopies } from "../home/copies";
import { defineSection, type ViewProps } from "../types";

interface Data {
  moot: Moot;
  answered: () => void;
}

function Full({ data }: ViewProps<Data>) {
  return <MootCard moot={data.moot} onAnswered={data.answered} />;
}

function Mini({ data }: ViewProps<Data>) {
  return (
    <section className="mini-section" aria-label="Already done">
      <h2 className="mini-title">Already done?</h2>
      <p className="mini-line">{data.moot.title}</p>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const { moot, refetch } = useMoot();
    const answered = useCopies("triage-moot", refetch);
    return { data: moot ? { moot, answered } : null, relevant: moot !== null };
  },
  Mini,
  Medium: Full,
  Full,
});
