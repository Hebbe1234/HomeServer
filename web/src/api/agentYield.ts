import { useEffect, useState } from "react";

// Mirrors the hub's GET /agents/yield (src/homeserver/api/agent_yield.py). Always approximate.

export interface AgentYieldRow {
  agent: string;
  runs: number;
  tokens: number;
  merged_prs: number;
  closed_issues: number;
  created_issues: number;
  tokens_per_merged_pr: number | null;
  idle_burn_runs: number;
  skipped_ticks?: number;
}
export interface AgentYield {
  approximate: boolean;
  note: string;
  agents: AgentYieldRow[];
}

const TIMEOUT_MS = 15_000;

/** Load the yield of the last `days` days. Rejects on any failure or an unexpected body. */
export async function fetchAgentYield(days: number, signal?: AbortSignal): Promise<AgentYield> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch(`/agents/yield?days=${days}`, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Partial<AgentYield>;
  if (!Array.isArray(body.agents) || typeof body.note !== "string") throw new Error("unexpected agent yield");
  return body as AgentYield;
}

/** With `seed` (data the caller already holds) it returns that and asks nothing. */
export function useAgentYield(days: number, seed?: AgentYield | null): { data: AgentYield | null; failed: boolean } {
  const [data, setData] = useState<AgentYield | null>(null);
  const [failed, setFailed] = useState(false);
  const seeded = seed !== undefined;
  useEffect(() => {
    if (seeded) return;
    const ctl = new AbortController();
    fetchAgentYield(days, ctl.signal).then(
      (d) => {
        setData(d);
        setFailed(false);
      },
      () => {
        if (!ctl.signal.aborted) setFailed(true);
      },
    );
    return () => ctl.abort();
  }, [days, seeded]);
  if (seeded) return { data: seed ?? null, failed: false };
  return { data, failed };
}
