import { fetchAgentYield, type AgentYield } from "../../api/agentYield";
import { AgentYieldSection as AgentYieldCard } from "../../components/AgentYieldSection";
import { Fold } from "../../components/Fold";
import { usePolled } from "../../hooks/usePolled";
import { sectionHref } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { plural } from "./words";
import { DEV_POLL_MS } from "./useDevActivity";

/** Same window as the card, so both ask for the same answer. */
const DAYS = 28;

// Module-level so that usePolled's load stays the same function between renders.
function loadYield(signal: AbortSignal): Promise<AgentYield> {
  return fetchAgentYield(DAYS, signal);
}

function Full({ data }: ViewProps<AgentYield>) {
  return (
    <Fold title="Agent yield">
      <AgentYieldCard preloaded={data} />
    </Fold>
  );
}

export default defineSection<AgentYield>({
  use: () => {
    const data = usePolled(loadYield, DEV_POLL_MS);
    return { data, relevant: data !== null && data.agents.length > 0 };
  },
  Mini: ({ data }) => {
    const runs = data.agents.reduce((sum, a) => sum + a.runs, 0);
    const merged = data.agents.reduce((sum, a) => sum + a.merged_prs, 0);
    return (
      <section className="mini-section" aria-label="Agent yield">
        <h2 className="mini-title">Agent yield</h2>
        <p className="mini-line">{plural(runs, "run", "runs")} in 4 weeks</p>
        <p className="mini-line">{plural(merged, "PR", "PRs")} merged in 4 weeks</p>
      </section>
    );
  },
  Medium: ({ data }) => (
    <section aria-label="Agent yield">
      <h2 className="cu-title">Agent yield, last 4 weeks</h2>
      <ul className="cu-rows" aria-label="Agents">
        {data.agents.map((a) => (
          <li key={a.agent} className="cu-row">
            <span className="cu-key">{a.agent}</span>
            <span className="cu-num">{plural(a.runs, "run", "runs")}</span>
            <span className="cu-num">{plural(a.merged_prs, "PR", "PRs")} merged</span>
          </li>
        ))}
      </ul>
      <p>
        <a href={sectionHref("agent-yield")}>All details</a>
      </p>
    </section>
  ),
  Full,
});
