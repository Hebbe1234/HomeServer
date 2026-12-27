import { MootCard } from "../components/MootCard";
import { TriageCard } from "../components/TriageCard";
import { BackLink } from "../components/SourcePage";
import { useTriage } from "../hooks/useTriage";

/** The triage card stack, opened from the "Triage (N)" link on the Day screen. */
export default function TriagePage() {
  const triage = useTriage();
  return (
    <div className="source-page">
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">Triage</h1>
      </header>
      <MootCard />
      {triage === null ? (
        <p className="empty">Loading</p>
      ) : triage.tasks.length === 0 ? (
        <p className="empty">Nothing to triage</p>
      ) : (
        <TriageCard
          tasks={triage.tasks}
          shortcuts={triage.shortcuts}
          tomorrowFirst={triage.tomorrowFirst}
        />
      )}
    </div>
  );
}
