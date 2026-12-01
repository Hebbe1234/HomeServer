import { useEffect, useState } from "react";

import { fetchGaps, type GapDay, type Gaps, type GapState } from "../api/gaps";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

/** State is told by colour, symbol and word, so it never relies on colour alone. */
export const STATE_INFO: Record<GapState, { symbol: string; label: string }> = {
  complete: { symbol: "✓", label: "complete" },
  partial: { symbol: "◐", label: "partial" },
  missing: { symbol: "✕", label: "missing" },
  unknown: { symbol: "?", label: "unknown (before the first logged run)" },
  permanent: { symbol: "■", label: "permanent gap (cannot be backfilled)" },
};

const LEGEND_ORDER: GapState[] = ["complete", "partial", "missing", "permanent", "unknown"];

/** The tooltip text of a day cell. */
export function dayTitle(source: string, d: GapDay): string {
  return `${source}, ${d.day}: ${STATE_INFO[d.state].label}, ${d.ok_runs} of ${d.expected_runs} runs`;
}

function Cell({ source, d, selected, onPick }: { source: string; d: GapDay; selected: boolean; onPick: () => void }) {
  const text = dayTitle(source, d);
  return (
    <button
      type="button"
      className={`gap-cell gap-${d.state}${selected ? " gap-selected" : ""}`}
      title={text}
      aria-label={text}
      aria-pressed={selected}
      onClick={onPick}
    >
      <span aria-hidden="true">{STATE_INFO[d.state].symbol}</span>
    </button>
  );
}

/** The completeness grid: one row per source, one cell per day, hourly detail on tap for dense sources. */
export default function GapsPage() {
  const now = useNow();
  const [data, setData] = useState<Gaps | null>(null);
  const [failed, setFailed] = useState(false);
  const [picked, setPicked] = useState<{ source: string; day: string } | null>(null);

  useEffect(() => {
    const ctl = new AbortController();
    fetchGaps(90, ctl.signal)
      .then((d) => {
        setData(d);
        setFailed(false);
      })
      .catch(() => {
        if (!ctl.signal.aborted) setFailed(true);
      });
    return () => ctl.abort();
  }, []);

  const pickedSource = data?.sources.find((s) => s.source === picked?.source);
  const pickedDay = pickedSource?.days.find((d) => d.day === picked?.day);

  return (
    <SourcePage
      label="Data completeness"
      now={now}
      error={failed && data === null}
      empty={data !== null && data.sources.length === 0}
      emptyText="No scheduled sources"
    >
      {data && data.sources.length > 0 && (
        <>
          <p className="forecast-intro">
            Was the data collected? One row per source, one cell per day for the last {data.days} days, oldest on the left.
            Tap a day for details; for sources polled often it also shows the hours.
          </p>
          <ul className="gap-legend" aria-label="Legend">
            {LEGEND_ORDER.map((s) => (
              <li key={s}>
                <span className={`gap-cell gap-${s}`} aria-hidden="true">
                  {STATE_INFO[s].symbol}
                </span>{" "}
                {STATE_INFO[s].label}
              </li>
            ))}
          </ul>
          <div className="gap-grid">
            {data.sources.map((s) => (
              <div key={s.source} className="gap-row" role="group" aria-label={s.source}>
                <span className="gap-name">{s.source}</span>
                <span className="gap-cells">
                  {s.days.map((d) => (
                    <Cell
                      key={d.day}
                      source={s.source}
                      d={d}
                      selected={picked?.source === s.source && picked.day === d.day}
                      onPick={() => setPicked({ source: s.source, day: d.day })}
                    />
                  ))}
                </span>
              </div>
            ))}
          </div>
          {pickedSource && pickedDay && (
            <section className="gap-detail" aria-label="Day details" role="status">
              <p>{dayTitle(pickedSource.source, pickedDay)}</p>
              {pickedDay.hours && (
                <div className="gap-hours" aria-label="Hours">
                  {pickedDay.hours.map((h, i) => {
                    const text = `${String(i).padStart(2, "0")}:00 ${STATE_INFO[h].label}`;
                    return (
                      <span key={i} className={`gap-cell gap-${h}`} title={text} aria-label={text}>
                        <span aria-hidden="true">{STATE_INFO[h].symbol}</span>
                      </span>
                    );
                  })}
                </div>
              )}
            </section>
          )}
        </>
      )}
    </SourcePage>
  );
}
