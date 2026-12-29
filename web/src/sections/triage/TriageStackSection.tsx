import type { Triage } from "../../api/triage";
import { TriageCard } from "../../components/TriageCard";
import { TRIAGE_POLL_MS } from "../../hooks/useTriage";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";
import { triageRequest } from "./useTriagePage";

/** One overdue task at a time, with a day to give it. */
function Full({ data }: ViewProps<Triage>) {
  return <TriageCard tasks={data.tasks} shortcuts={data.shortcuts} tomorrowFirst={data.tomorrowFirst} />;
}

function Mini({ data }: ViewProps<Triage>) {
  const n = data.tasks.length;
  const first = data.tasks[0];
  return (
    <section className="mini-section" aria-label="Triage stack">
      <h2 className="mini-title">Triage</h2>
      <p className="mini-line">{n === 1 ? "1 task waits" : `${n} tasks wait`}</p>
      {first && <p className="mini-line">{first.content}</p>}
    </section>
  );
}

export default defineSection<Triage>({
  use: () => {
    const triage = usePolled(triageRequest, TRIAGE_POLL_MS);
    return { data: triage, relevant: triage !== null && triage.tasks.length > 0, showWhenAlways: true };
  },
  Mini,
  Medium: Full,
  Full,
});
