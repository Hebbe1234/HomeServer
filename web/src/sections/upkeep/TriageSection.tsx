import type { Triage } from "../../api/triage";
import { TriageLink } from "../../components/TriageLink";
import { useTriage } from "../../hooks/useTriage";
import { TRIAGE_HREF } from "../../route";
import { defineSection, type ViewProps } from "../types";

function Mini({ data }: ViewProps<Triage>) {
  const n = data.tasks.length;
  return (
    <section className="mini-section" aria-label="Triage">
      <h2 className="mini-title">Triage</h2>
      <p className="mini-line">
        <a href={TRIAGE_HREF}>{n === 1 ? "1 task waits" : `${n} tasks wait`}</a>
      </p>
    </section>
  );
}

function Card({ data }: ViewProps<Triage>) {
  return <TriageLink triage={data} />;
}

export default defineSection<Triage>({
  use: () => {
    const data = useTriage();
    return { data, relevant: (data?.tasks.length ?? 0) > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
