import { useAgentYield, type AgentYield } from "../api/agentYield";

const DAYS = 28;

function tokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(n);
}

/** Dev page table: what each agent type cost in tokens and shipped over the last four weeks. */
export function AgentYieldSection({ preloaded }: { preloaded?: AgentYield | null } = {}) {
  const { data, failed } = useAgentYield(DAYS, preloaded);
  return (
    <section className="ay" aria-label="Agent yield">
      <h2 className="cu-title">Agent yield, last 4 weeks</h2>
      {failed && !data && <p className="empty">Agent yield could not be loaded</p>}
      {data && data.agents.length === 0 && <p className="empty">No agent runs yet</p>}
      {data && data.agents.length > 0 && (
        <div className="ay-scroll">
          <table className="ay-table">
            <thead>
              <tr>
                <th scope="col">Agent</th>
                <th scope="col">Runs</th>
                <th scope="col">Tokens</th>
                <th scope="col">PRs merged</th>
                <th scope="col">Issues closed</th>
                <th scope="col">Issues created</th>
                <th scope="col">Tokens per merged PR</th>
                <th scope="col">Idle burn</th>
              </tr>
            </thead>
            <tbody>
              {data.agents.map((a) => (
                <tr key={a.agent}>
                  <th scope="row">{a.agent}</th>
                  <td>{a.runs}</td>
                  <td>{tokens(a.tokens)}</td>
                  <td>{a.merged_prs}</td>
                  <td>{a.closed_issues}</td>
                  <td>{a.created_issues}</td>
                  <td>{a.tokens_per_merged_pr === null ? "–" : tokens(a.tokens_per_merged_pr)}</td>
                  <td>{a.idle_burn_runs}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && <p className="ay-note">{data.note}</p>}
    </section>
  );
}
