import { TRIAGE_HREF } from "../route";
import type { Triage } from "../api/triage";

/** "Triage (N)" link on the Day screen; renders nothing when there is nothing to triage. */
export function TriageLink({ triage }: { triage: Triage | null }) {
  const n = triage?.tasks.length ?? 0;
  if (n === 0) return null;
  return (
    <nav className="sources-row" aria-label="Triage">
      <a className="source-pill" href={TRIAGE_HREF}>
        Triage ({n})
      </a>
    </nav>
  );
}
