import { useEffect, useState } from "react";

import { fetchDevActivity, type DevActivity } from "../api/devActivity";
import { AgentYieldSection } from "../components/AgentYieldSection";
import { ClaudeUsageSection } from "../components/ClaudeUsageSection";
import { DevChart } from "../components/DevChart";
import { Fold } from "../components/Fold";
import { MergedTotalChart } from "../components/MergedTotalChart";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

function Numeral({ label, value }: { label: string; value: number | null }) {
  return (
    <div className="dev-num">
      <div className="dev-value">{value ?? "–"}</div>
      <div className="dev-label">{label}</div>
    </div>
  );
}

/** The Dev source page: backlog, ideas and PRs merged in the last 24 h, with their daily history. */
export function DevPage() {
  const now = useNow();
  const [data, setData] = useState<DevActivity | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const ctl = new AbortController();
    fetchDevActivity(ctl.signal)
      .then((d) => {
        setData(d);
        setFailed(false);
      })
      .catch(() => {
        if (!ctl.signal.aborted) setFailed(true);
      });
    return () => ctl.abort();
  }, []);

  return (
    <SourcePage
      label="Dev"
      updatedAt={data?.as_of}
      now={now}
      stale={data?.stale}
      error={failed && data === null}
    >
      {data && (
        <>
          <section className="dev-nums" aria-label="Counts">
            <Numeral label="Backlog" value={data.backlog} />
            <Numeral label="Ideas" value={data.ideas} />
            <Numeral label="Merged, 24 h" value={data.merged_24h} />
            <Numeral label="Merged, total" value={data.merged_total} />
          </section>
          <Fold title="Daily history" status={`${data.history.length} days`}>
            <DevChart history={data.history} />
            <MergedTotalChart history={data.history} />
          </Fold>
          <Fold title="Claude usage">
            <ClaudeUsageSection />
          </Fold>
          <Fold title="Agent yield">
            <AgentYieldSection />
          </Fold>
        </>
      )}
    </SourcePage>
  );
}
